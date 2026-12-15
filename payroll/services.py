"""2권 16장: 급여 계산 구조(지급 쪽). 공제·세금은 17장.

계산 순서
1. 그달 재직 중인 직원마다 고정 지급 항목(EmployeePay)을 읽는다. 달 중간 입사·퇴사는 달력 일수로 나눈다(예제 회사 규정).
2. 통상시급 = 일한 그날의 통상임금 항목 합계 ÷ 월 소정 근로시간(MONTHLY_HOURS, 규칙 표).
3. 근태(14장 월 합계) → 연장·야간·휴일 수당, 모자란 소정 근로 공제(무급, 예제 회사 규정).
4. 줄마다 basis 에 계산식을 남겨, 급여 명세서에서 그대로 보여 준다.
돈 계산은 원 단위 반올림(common.money.won)을 줄마다 한 번만 한다.
"""
import calendar
import datetime as dt
from decimal import Decimal

from django.db import transaction
from django.db.backends.postgresql.psycopg_any import DateRange

from common.money import won
from common.services import BusinessError, audit
from hr import services as hs
from hr.models import DailyAttendance, Employee, LeaveOfAbsence

from .models import EmployeePay, PayItem, PayLine, PayrollRun, PayRule


def rule(key, day):
    r = PayRule.objects.filter(key=key, period__contains=day).first()
    if r is None:
        raise BusinessError(f'{day} 에 쓸 규칙 {key} 이(가) 없습니다. 규칙 표를 채우세요.')
    return r.value


def set_rule(key, value, start, source, checked_on, end=None):
    """규칙 값 넣기. 이전 값은 start 전날까지로 닫는다(겹치면 DB 가 막는다)."""
    with transaction.atomic():
        prev = PayRule.objects.select_for_update().filter(key=key, period__contains=start).first()
        if prev is not None:
            if prev.period.lower == start:
                raise BusinessError('같은 날 시작하는 값이 이미 있습니다.')
            prev.period = DateRange(prev.period.lower, start)
            prev.save(update_fields=['period'])
        return PayRule.objects.create(key=key, value=Decimal(str(value)), period=DateRange(start, end),
                                      source=source, checked_on=checked_on)


def set_pay(emp, item_code, amount, start, end=None):
    """직원 고정 항목. 이전 값은 start 전날까지로 닫는다."""
    item = PayItem.objects.get(code=item_code)
    with transaction.atomic():
        prev = EmployeePay.objects.select_for_update().filter(employee=emp, item=item, period__contains=start).first()
        if prev is not None:
            prev.period = DateRange(prev.period.lower, start)
            prev.save(update_fields=['period'])
        return EmployeePay.objects.create(employee=emp, item=item, amount=amount, period=DateRange(start, end))


def month_range(yyyymm):
    y, m = int(yyyymm[:4]), int(yyyymm[4:])
    return dt.date(y, m, 1), dt.date(y, m, calendar.monthrange(y, m)[1])


def _employed_days(emp, first, last):
    s = max(first, emp.hire_date)
    e = min(last, emp.retire_date) if emp.retire_date else last
    return max((e - s).days + 1, 0)


def _paid_days(emp, first, last):
    """그달 중 재직했고 휴직이 아닌 날(휴직은 무급: 예제 회사 규정)."""
    off = [a.period for a in LeaveOfAbsence.objects.filter(
        employee=emp, period__overlap=DateRange(first, last + dt.timedelta(1)))]
    days = [first + dt.timedelta(i) for i in range((last - first).days + 1)]
    return [d for d in days if hs.employed_on(emp, d) and not any(d in p for p in off)]


def _fixed(emp, first, last):
    """그달 고정 항목 {코드: [금액, 근거]}. 중간 입사·퇴사·휴직·금액 변경은 해당하는 날 수만큼."""
    days_in = (last - first).days + 1
    paid = _paid_days(emp, first, last)
    out = {}
    for p in EmployeePay.objects.filter(employee=emp, period__overlap=DateRange(first, last + dt.timedelta(1))
                                        ).select_related('item').order_by('item__sort', 'period'):
        n = sum(1 for d in paid if d in p.period)
        if not n:
            continue
        amt = Decimal(p.amount) * n / days_in       # 반올림은 구간을 다 더한 뒤 한 번만
        why = f'{p.amount:,}원' if n == days_in else f'{p.amount:,}원 × {n}/{days_in}일'
        if p.item.code in out:
            out[p.item.code][0] += amt
            out[p.item.code][1] += ' + ' + why
        else:
            out[p.item.code] = [amt, why]
    return {code: [won(amt), why] for code, (amt, why) in out.items()}


def _check_attendance(emp, first, last):
    """근태가 계산되지 않은 근무일이 있으면 멈춘다. 그냥 두면 결근도 만근으로 지급된다."""
    have = set(DailyAttendance.objects.filter(employee=emp, work_date__range=(first, last))
               .values_list('work_date', flat=True))
    missing = [d for d in hs.workdays(emp, first, last) if d not in have]
    if missing:
        raise BusinessError(f'{emp.name} {missing[0]} 근태가 계산되지 않았습니다.')


def _check_pay(emp, first, last):
    """통상임금 항목(기본급)이 없는 날이 있으면 멈춘다. 그냥 두면 그날 치가 조용히 빠진 급여가 나간다."""
    spans = list(EmployeePay.objects.filter(employee=emp, item__ordinary=True).values_list('period', flat=True))
    missing = [d for d in _paid_days(emp, first, last) if not any(d in p for p in spans)]
    if missing:
        raise BusinessError(f'{emp.name} {missing[0]} 에 쓸 기본급이 없습니다. 고정 항목의 시작일을 확인하세요.')


def compute_employee(emp, yyyymm):
    """한 사람의 그달 지급 줄 목록 [(item_code, amount, basis)]. 저장하지 않는다(미리 보기·시험용)."""
    first, last = month_range(yyyymm)
    _check_attendance(emp, first, last)
    _check_pay(emp, first, last)
    lines = [(code, amt, why) for code, (amt, why) in _fixed(emp, first, last).items()]
    # 통상시급은 일한 '그날'의 통상임금으로 구한다. 달 중간에 임금이 바뀌면 날마다 시급이 다르다
    ordinary = list(EmployeePay.objects.filter(employee=emp, item__ordinary=True, period__overlap=DateRange(
        first, last + dt.timedelta(1))))
    days = list(DailyAttendance.objects.filter(employee=emp, work_date__range=(first, last)).order_by('work_date'))
    rules = {}

    def on(key, day):
        if (key, day) not in rules:
            rules[key, day] = rule(key, day)
        return rules[key, day]

    def pay(code, field, rate_of, label, sign=1):
        by = {}                                  # {(그날 통상임금, 월 소정 시간, 배율): 분}. 규칙도 일한 그날의 값
        for d in days:
            if getattr(d, field):
                base = sum(p.amount for p in ordinary if d.work_date in p.period)
                key = (base, on('MONTHLY_HOURS', d.work_date), rate_of(d.work_date))
                by[key] = by.get(key, 0) + getattr(d, field)
        if not by:
            return
        amt = won(sum(Decimal(b) * m * rate / (hours * 60) for (b, hours, rate), m in by.items()))
        why = ' + '.join(f'통상시급 {b:,}원÷{float(hours):g}시간 × {m / 60:g}시간 × {float(rate):g}'
                         for (b, hours, rate), m in by.items())
        lines.append((code, sign * amt, f'{why} ({label})'))

    pay('OT_PAY', 'overtime', lambda d: 1 + on('OT_RATE', d), '연장')
    pay('HOL_PAY', 'holiday', lambda d: 1 + on('HOL_RATE', d), '휴일 8시간까지')
    pay('HOL_PAY8', 'holiday_over8', lambda d: 1 + on('HOL_OVER8_RATE', d), '휴일 8시간 넘음')
    pay('NIGHT_PAY', 'night', lambda d: on('NIGHT_RATE', d), '야간 가산분만')
    pay('ABSENT_DED', 'short', lambda d: Decimal(1), '지각·조퇴·결근, 무급', -1)
    return lines


def employees_in(yyyymm):
    first, last = month_range(yyyymm)
    return [e for e in Employee.objects.order_by('emp_no') if _employed_days(e, first, last) > 0]


@transaction.atomic
def run_payroll(yyyymm, pay_date, user):
    """정기 급여 계산. 근태 마감이 먼저, 확정 전까지는 다시 돌리면 줄을 지우고 새로 만든다."""
    from finance.models import PeriodClose
    from .deduct import compute_all
    if not PeriodClose.objects.filter(kind='ATTEND', yyyymm=yyyymm).exists():
        raise BusinessError('근태 마감을 먼저 하세요.')
    run, _ = PayrollRun.objects.get_or_create(
        yyyymm=yyyymm, kind='REGULAR', defaults=dict(pay_date=pay_date, created_by=user, updated_by=user))
    run = PayrollRun.objects.select_for_update().get(pk=run.pk)
    if run.status == 'CONFIRMED':
        raise BusinessError('확정된 급여입니다. 정정은 정정 급여로 하세요.')
    run.lines.all().delete()
    save_lines(run, compute_all(yyyymm, pay_date))
    run.pay_date, run.updated_by = pay_date, user
    run.save(update_fields=['pay_date', 'updated_by', 'updated_at'])
    audit(user, 'COMPUTE', run, after={'yyyymm': yyyymm, 'lines': run.lines.count()})
    return run


def save_lines(run, rows):
    """rows: {(직원, 항목 코드): (금액, 근거)}. 0원 줄은 남기지 않는다."""
    items = {i.code: i for i in PayItem.objects.all()}
    PayLine.objects.bulk_create([PayLine(run=run, employee=emp, item=items[code], amount=amt, basis=why[:300])
                                 for (emp, code), (amt, why) in rows.items() if amt])


def total(run, emp, kind):
    return sum(l.amount for l in run.lines.filter(employee=emp, item__kind=kind))


def gross(run, emp):
    return total(run, emp, 'EARN')


def net(run, emp):
    """차인 지급액 = 지급 - 공제. 사업주 부담은 들어가지 않는다."""
    return total(run, emp, 'EARN') - total(run, emp, 'DEDUCT')
