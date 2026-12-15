"""2권 17장: 공제 계산.

- 국민연금: 기준소득월액을 상·하한 안으로 넣고 천 원 미만을 버린 뒤 요율(직원·회사 각각).
- 건강보험: 보수월액 × 요율의 절반씩(월 보험료 상·하한 안에서, 건강보험법 제69조 제6항). 장기요양: 건강보험료 × (장기요양 요율 ÷ 건강보험 요율, 소수 다섯째 자리 반올림).
- 위 셋은 자격을 얻은 다음 달부터. 단 1일에 입사했으면 그달부터.
- 고용보험: 그달 과세 급여 × 요율(예제 회사의 방식. 공단 고지액으로 걷는 회사는 조정 입력으로 바꾼다).
- 소득세: 지급일에 유효한 간이세액표 → 자녀 공제 → 80/100/120%. 지방소득세는 소득세의 10%.
- 모두 10원 미만 버림. 공단 고지액과 다르면 고지액이 맞다 → PayAdjustment(SET).
산재보험(전액 회사 부담, 회사마다 요율이 다름)과 상여·퇴직 소득은 이 책 범위 밖이다.
"""
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.backends.postgresql.psycopg_any import DateRange, NumericRange

from common.money import cut
from common.services import BusinessError, audit

from .models import PayAdjustment, PayItem, PayProfile, TaxBracket
from .services import compute_employee, employees_in, month_range, rule


SMALL_TAX = 1000      # 소득세 원천징수 세액이 천 원 미만이면 걷지 않는다(소득세법 제86조)


def set_profile(emp, start, **values):
    """공제 기준 넣기. 바뀌지 않은 값은 이전 줄에서 이어받고, 이전 줄은 start 전날까지로 닫는다."""
    keys = ['nps_base', 'health_base', 'emp_insured', 'family', 'children', 'tax_percent']
    with transaction.atomic():
        prev = PayProfile.objects.select_for_update().filter(employee=emp, period__contains=start).first()
        if prev is not None:
            values = {k: getattr(prev, k) for k in keys} | values
            if prev.period.lower == start:
                raise BusinessError('같은 날 시작하는 공제 기준이 이미 있습니다.')
            prev.period = DateRange(prev.period.lower, start)
            prev.save(update_fields=['period'])
        return PayProfile.objects.create(employee=emp, period=DateRange(start, None), **values)


@transaction.atomic
def load_tax_table(rows, start, source):
    """간이세액표 넣기. rows: [(이상, 미만, [가족 1명 세액, 2명, …])] 단위는 원. 이전 표는 start 전날까지로 닫는다.
    구간이 비거나 겹치면 거부한다(빈 구간은 나중에 세금 0원으로 잘못 읽히기 쉽다).
    실제 표는 세금이 없는 낮은 급여를 싣지 않고 77만 원쯤에서 시작한다 → 0원부터 첫 줄까지는 세액 0원으로 채운다."""
    rows = sorted(rows, key=lambda r: r[0])
    if not rows or rows[0][0] < 0:
        raise BusinessError('간이세액표에 줄이 없거나 금액이 음수입니다.')
    if rows[0][0] > 0 and rows[0][2]:
        if rows[0][2][0] != 0 and rows[0][0] > 1_000_000:          # 앞쪽 줄이 잘려 나간 표
            raise BusinessError(f'간이세액표의 첫 줄이 {rows[0][0]:,}원입니다. 앞 구간이 빠지지 않았는지 확인하세요.')
        rows.insert(0, (0, rows[0][0], [0] * len(rows[0][2])))
    for a, b in zip(rows, rows[1:]):
        if a[1] != b[0]:
            raise BusinessError(f'간이세액표 구간이 이어지지 않습니다: {a[1]:,}원 다음이 {b[0]:,}원')
    if len({len(r[2]) for r in rows}) != 1 or not rows[0][2]:
        raise BusinessError('간이세액표의 가족 수 칸이 없거나 개수가 줄마다 다릅니다.')
    for old in TaxBracket.objects.select_for_update().filter(period__contains=start):
        if old.period.lower == start:
            raise BusinessError('같은 날 시작하는 간이세액표가 이미 있습니다.')
        old.period = DateRange(old.period.lower, start)
        old.save(update_fields=['period'])
    TaxBracket.objects.bulk_create([
        TaxBracket(period=DateRange(start, None), wage=NumericRange(lo, hi), family=n, tax=tax, source=source)
        for lo, hi, taxes in rows for n, tax in enumerate(taxes, 1)])


def income_tax(taxable, prof, pay_date):
    b = TaxBracket.objects.filter(period__contains=pay_date, wage__contains=taxable, family=prof.family).first()
    if b is None:
        raise BusinessError(f'{pay_date} 간이세액표에 과세 급여 {taxable:,}원·가족 {prof.family}명 칸이 없습니다. '
                            '표를 넣거나(표를 넘는 급여는) 조정 입력으로 소득세를 정하세요.')
    tax, why = b.tax, f'간이세액표 {taxable:,}원·가족 {prof.family}명 {b.tax:,}원'
    if prof.children:
        credit = int(rule('CHILD_TAX_1', pay_date)) if prof.children == 1 else int(
            rule('CHILD_TAX_2', pay_date) + rule('CHILD_TAX_MORE', pay_date) * (prof.children - 2))
        tax, why = max(tax - credit, 0), why + f' - 자녀 {prof.children}명 {credit:,}원'
    if prof.tax_percent != 100:
        why += f' × {prof.tax_percent}%'
    tax = cut(Decimal(tax) * prof.tax_percent / 100)
    if 0 < tax < SMALL_TAX:
        return 0, why + f' = {tax:,}원, {SMALL_TAX:,}원 미만이라 걷지 않음'
    return tax, why


def _insured_this_month(emp, first):
    """건강보험·국민연금: 자격을 얻은 다음 달부터, 1일에 얻었으면 그달부터."""
    return emp.hire_date <= first


def compute_full(emp, yyyymm, pay_date):
    """지급 + 공제 + 회사 부담 + 사람이 넣은 조정. {항목 코드: (금액, 근거)}"""
    first, last = month_range(yyyymm)
    items = {i.code: i for i in PayItem.objects.all()}
    adj = {(a.item.code, a.mode): a for a in PayAdjustment.objects.filter(
        employee=emp, yyyymm=yyyymm).select_related('item')}
    out = {}

    def put(code, make):
        """조정(SET)이 있으면 계산하지 않고 그 금액을 쓴다 → 표를 넘는 급여도 멈추지 않는다."""
        if (code, 'SET') in adj:
            a = adj[(code, 'SET')]
            amt, why = a.amount, f'입력값: {a.reason}'
        else:
            amt, why = make() if make else (0, '')
        if (code, 'ADD') in adj:
            a = adj[(code, 'ADD')]
            amt, why = amt + a.amount, (why + ' ' if why else '') + f'{a.amount:+,}원({a.reason})'
        if amt:
            out[code] = (amt, why)
        return amt

    earn = {code: (amt, why) for code, amt, why in compute_employee(emp, yyyymm)}
    for code in list(earn) + [c for c, _ in adj if items[c].kind == 'EARN' and c not in earn]:
        put(code, lambda c=code: earn.get(c, (0, '')))

    day = min(last, emp.retire_date or last)
    prof = PayProfile.objects.filter(employee=emp, period__contains=day).first()
    if prof is None:
        raise BusinessError(f'{emp.name} 의 공제 기준(보험 기준액·가족 수)이 없습니다.')

    taxable = 0
    for code, (amt, _) in out.items():
        if items[code].taxable:
            taxable += amt
        elif code == 'MEAL':                       # 비과세 한도를 넘는 식대는 과세
            taxable += max(amt - int(rule('MEAL_LIMIT', pay_date)), 0)
    taxable = max(taxable, 0)

    on = _insured_this_month(emp, first)
    none = (0, '')

    def nps():
        if not (on and prof.nps_base):
            return none
        base = max(min(prof.nps_base, int(rule('NPS_MAX', last))), int(rule('NPS_MIN', last))) // 1000 * 1000
        r = rule('NPS_RATE', last)
        return cut(base * r), f'기준소득월액 {base:,}원 × {float(r * 100):g}%'

    def health():
        if not (on and prof.health_base):
            return none
        r = rule('HEALTH_RATE', last) / 2
        raw, why = prof.health_base * r, f'보수월액 {prof.health_base:,}원 × {float(r * 100):g}%'
        lo, hi = rule('HEALTH_MIN', last) / 2, rule('HEALTH_MAX', last) / 2      # 월 보험료 상·하한(노사 합계)의 절반
        if raw > hi or raw < lo:
            raw, why = (hi, why + ' → 상한') if raw > hi else (lo, why + ' → 하한')
        return cut(raw), why

    def ltc(base):
        def f():
            if not base:
                return none
            r = (rule('LTC_RATE', last) / rule('HEALTH_RATE', last)).quantize(Decimal('0.0001'), ROUND_HALF_UP)
            return cut(base * r), f'건강보험료 {base:,}원 × {float(r * 100):g}%'
        return f

    def empins(firm):
        def f():
            if not prof.emp_insured:
                return none
            r = rule('EMPINS_RATE', last) / 2
            amt, why = cut(taxable * r), f'과세 급여 {taxable:,}원 × {float(r * 100):g}%'
            if firm:
                r2 = rule('EMPINS_FIRM_RATE', last)
                amt, why = amt + cut(taxable * r2), why + f' + {float(r2 * 100):g}%(고용안정)'
            return amt, why
        return f

    put('NPS', nps)
    put('F_NPS', nps)
    h = put('HEALTH', health)
    put('LTC', ltc(h))
    fh = put('F_HEALTH', health)
    put('F_LTC', ltc(fh))
    put('EMPINS', empins(False))
    put('F_EMPINS', empins(True))
    tax = put('INCTAX', lambda: income_tax(taxable, prof, pay_date))

    def local():
        r = rule('LOCTAX_RATE', pay_date)
        return cut(tax * r), f'소득세 {tax:,}원 × {float(r * 100):g}%'
    put('LOCTAX', local)
    done = {'NPS', 'F_NPS', 'HEALTH', 'LTC', 'F_HEALTH', 'F_LTC', 'EMPINS', 'F_EMPINS', 'INCTAX', 'LOCTAX'}
    for code in dict.fromkeys(c for c, _ in adj):
        if items[code].kind != 'EARN' and code not in done:
            put(code, None)
    return out


def compute_all(yyyymm, pay_date):
    return {(emp, code): v for emp in employees_in(yyyymm)
            for code, v in compute_full(emp, yyyymm, pay_date).items()}


def adjust(emp, yyyymm, item_code, mode, amount, reason, user):
    """공단 고지액(SET)·연말정산(ADD, 환급은 음수) 같은 값을 사유와 함께 넣는다. 이미 있으면 바꾼다."""
    if not reason:
        raise BusinessError('조정하는 이유를 적어 주세요.')
    item = PayItem.objects.filter(code=item_code).first()
    if item is None:
        raise BusinessError(f'없는 급여 항목입니다: {item_code}')
    if item.ordinary:
        # 통상임금 항목을 여기서 바꾸면 연장·야간·휴일 수당이 옛 시급으로 남는다
        raise BusinessError(f'{item.name} 은(는) 조정으로 바꾸지 않습니다. 고정 항목의 금액과 적용일을 고치세요. '
                            '한 번만 주는 돈은 기타 지급(EXTRA)으로 넣으세요.')
    with transaction.atomic():
        old = PayAdjustment.objects.filter(employee=emp, yyyymm=yyyymm, item=item, mode=mode).first()
        a, _ = PayAdjustment.objects.update_or_create(
            employee=emp, yyyymm=yyyymm, item=item, mode=mode,
            defaults=dict(amount=amount, reason=reason, updated_by=user), create_defaults=dict(
                amount=amount, reason=reason, created_by=user, updated_by=user))
        audit(user, 'PAY_ADJUST', a, before={'amount': old.amount} if old else None,
              after={'yyyymm': yyyymm, 'item': item_code, 'mode': mode, 'amount': amount, 'reason': reason})
    return a
