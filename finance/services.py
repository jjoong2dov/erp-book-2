import re

from django.db import connection, transaction
from django.db.models import Sum

from common.services import BusinessError, audit, next_doc_no

from .models import Payment, PaymentAllocation, PartnerOpeningBalance, PeriodClose, TradeVoucher

VAT_RATE = 10  # 부가가치세 10%, 원 미만 버림


def ensure_period_open(day, kind='TRADE'):
    """확정 함수의 트랜잭션 안에서 부른다. 마감 테이블에 SHARE 잠금을 걸어 두므로,
    확정이 끝날 때까지 마감(close_period)이 기다리고, 마감 중에 시작한 확정은 마감이 끝난 뒤 본다."""
    from django.db import connection
    with connection.cursor() as c:
        c.execute('LOCK TABLE finance_periodclose IN SHARE MODE')
    if PeriodClose.objects.filter(kind=kind, yyyymm__gte=day.strftime('%Y%m')).exists():
        raise BusinessError(f'{day:%Y-%m} 은(는) 마감된 기간입니다.')


def make_voucher(kind, partner, day, source_type, source_id, supply, user, vat=None):
    """입고·출고·반품 확정 안에서 부른다. 같은 원문서로 두 번 만들면 DB 유일 조건이 막는다.
    vat: 반품처럼 원래 전표의 세액에서 나눠 온 값이 있으면 그것을 쓴다."""
    if vat is None:
        vat = abs(supply) * VAT_RATE // 100 * (1 if supply >= 0 else -1)
    v = TradeVoucher.objects.create(
        doc_no=next_doc_no('TV', day), kind=kind, partner=partner, voucher_date=day,
        source_type=source_type, source_id=source_id, supply_amount=supply, vat=vat,
        total=supply + vat, created_by=user, updated_by=user)
    return v


@transaction.atomic
def record_payment(kind, partner, day, amount, user, method_code='BANK', memo=''):
    ensure_period_open(day)
    p = Payment.objects.create(doc_no=next_doc_no('PY', day), kind=kind, partner=partner,
                               paid_date=day, amount=amount, method_code=method_code,
                               memo=memo, created_by=user, updated_by=user)
    audit(user, 'PAYMENT', p, after={'kind': kind, 'amount': amount})
    from accounting.rules import on_payment   # 2권 12장
    on_payment(p, user)
    return p


@transaction.atomic
def allocate(payment_id, voucher_id, amount, user, day=None):
    """수금·지급을 전표에 맞춘다. 남은 금액보다 많이 맞출 수 없다.
    day: 배분한 날(2권 10장). 비우면 결제일과 전표 날짜 중 늦은 날. 마감한 달에는 배분하지 않는다."""
    p = Payment.objects.select_for_update().get(pk=payment_id)
    v = TradeVoucher.objects.select_for_update().get(pk=voucher_id)
    day = day or max(p.paid_date, v.voucher_date)
    ensure_period_open(day)
    if day < max(p.paid_date, v.voucher_date):
        raise BusinessError(f'맞춘 날은 결제일({p.paid_date})과 전표 날짜({v.voucher_date})보다 앞설 수 없습니다.')
    if p.purpose != 'TRADE':
        raise BusinessError('거래 대금이 아닌 결제는 전표에 맞출 수 없습니다.')
    want = 'SALES' if p.kind == 'IN' else 'PURCHASE'
    if v.kind != want or v.partner_id != p.partner_id:
        raise BusinessError('거래처나 종류가 맞지 않는 전표입니다.')
    if v.total <= 0:
        raise BusinessError('반품 전표에는 맞출 수 없습니다. 원래 전표에 반품을 뺀 금액만 맞추세요.')
    left = p.amount - p.allocated - p.refunded
    if amount <= 0 or amount > left:
        raise BusinessError(f'남은 결제 금액({left:,}원)을 넘습니다.')
    if amount > v.total - v.paid:
        raise BusinessError(f'전표의 남은 금액({v.total - v.paid:,}원)을 넘습니다.')
    PaymentAllocation.objects.create(payment=p, voucher=v, amount=amount, alloc_date=day)
    p.allocated += amount
    p.save(update_fields=['allocated'])
    v.paid += amount
    v.save(update_fields=['paid'])
    return v


def partner_balance(partner):
    """거래처 잔액. 미수금 = 기초 + 매출 전표 - 수금, 미지급금 = 기초 + 매입 전표 - 지급."""
    def s(qs, f):
        return qs.aggregate(x=Sum(f))['x'] or 0
    ob = {o.kind: o.amount for o in PartnerOpeningBalance.objects.filter(partner=partner)}
    # 2권 10장: 거래 대금(TRADE)만 빼고, 선입금을 돌려준 돈(REFUND)은 다시 더한다
    recv = (ob.get('RECV', 0) + s(TradeVoucher.objects.filter(partner=partner, kind='SALES'), 'total')
            - s(Payment.objects.filter(partner=partner, kind='IN', purpose='TRADE'), 'amount')
            + s(Payment.objects.filter(partner=partner, kind='OUT', purpose='REFUND'), 'amount'))
    pay = (ob.get('PAY', 0) + s(TradeVoucher.objects.filter(partner=partner, kind='PURCHASE'), 'total')
           - s(Payment.objects.filter(partner=partner, kind='OUT', purpose='TRADE'), 'amount')
           + s(Payment.objects.filter(partner=partner, kind='IN', purpose='REFUND'), 'amount'))
    return {'receivable': recv, 'payable': pay}


@transaction.atomic
def close_period(yyyymm, user, kind='TRADE'):
    """월 마감. INSERT 는 진행 중인 확정(SHARE 잠금)이 모두 끝날 때까지 기다린다.
    2권 13장: kind 별로. 앞 단계가 마감되어야 다음 단계를 마감한다(BEFORE 표)."""
    if kind not in dict(PeriodClose.KINDS):
        raise BusinessError('마감 종류가 올바르지 않습니다.')
    if not re.fullmatch(r'[0-9]{6}', yyyymm) or int(yyyymm[:4]) < 1 or not 1 <= int(yyyymm[4:]) <= 12:
        raise BusinessError('마감할 달이 올바르지 않습니다.')
    # 마감끼리도 줄을 세운다. 이 잠금은 자기 자신과, 확정 쪽의 SHARE 잠금과 모두 부딪친다.
    with connection.cursor() as c:
        c.execute('LOCK TABLE finance_periodclose IN SHARE ROW EXCLUSIVE MODE')
    if PeriodClose.objects.filter(kind=kind, yyyymm__gte=yyyymm).exists():
        raise BusinessError(f'{yyyymm[:4]}-{yyyymm[4:]} 은(는) 이미 마감되었습니다.')
    # 한 달을 건너뛰면 그달은 검사 없이 잠긴다(잠금은 '그달까지'라서). 그래서 앞 달부터 차례로만 마감한다
    last = PeriodClose.objects.filter(kind=kind).order_by('-yyyymm').first()
    if last:
        y, m = divmod(int(last.yyyymm[:4]) * 12 + int(last.yyyymm[4:]), 12)     # 마지막 마감의 다음 달
        if yyyymm != f'{y:04d}{m + 1:02d}':
            raise BusinessError(f'{y}-{m + 1:02d} 마감이 먼저입니다. 앞 달부터 차례로 마감하세요.')
    for need in CLOSE_BEFORE.get(kind, []):
        if not PeriodClose.objects.filter(kind=need, yyyymm=yyyymm).exists():
            raise BusinessError(f'{dict(PeriodClose.KINDS)[need]} 마감을 먼저 하세요.')
    if kind == 'TRADE':
        from inventory.doc_services import check_before_close as check_counts
        check_counts(yyyymm)
    if kind == 'ATTEND':
        from hr.attendance import check_before_close as check_attendance
        check_attendance(yyyymm)
    if kind == 'PAYROLL':
        from payroll.confirm import check_before_close as check_payroll
        check_payroll(yyyymm)
    if kind == 'BOOKS':
        from accounting.reports import check_before_close
        check_before_close(yyyymm)
    PeriodClose.objects.create(yyyymm=yyyymm, kind=kind, closed_by=user)


# 2권 13장: 이 마감을 하려면 같은 달에 먼저 끝나 있어야 하는 마감
CLOSE_BEFORE = {'PAYROLL': ['ATTEND'], 'BOOKS': ['TRADE', 'PAYROLL']}


@transaction.atomic
def reopen_period(yyyymm, user, kind, reason):
    """마감 풀기(재무 책임자만). 그 종류의 가장 나중 마감만, 뒤 단계가 풀린 뒤에만 푼다."""
    if not (user.is_superuser or user.has_perm('finance.delete_periodclose')):
        raise BusinessError('마감을 풀 권한이 없습니다.')
    if not reason:
        raise BusinessError('마감을 푸는 이유를 적어 주세요.')
    with connection.cursor() as c:
        c.execute('LOCK TABLE finance_periodclose IN SHARE ROW EXCLUSIVE MODE')
    pc = PeriodClose.objects.filter(kind=kind, yyyymm=yyyymm).first()
    if pc is None:
        raise BusinessError('마감되지 않은 달입니다.')
    if PeriodClose.objects.filter(kind=kind, yyyymm__gt=yyyymm).exists():
        raise BusinessError('뒤 달 마감부터 푸세요.')
    later = [k for k, needs in CLOSE_BEFORE.items() if kind in needs]
    if PeriodClose.objects.filter(kind__in=later, yyyymm=yyyymm).exists():
        raise BusinessError('이 마감에 기대는 다음 단계 마감(회계 등)을 먼저 푸세요.')
    pc.delete()
    audit(user, 'REOPEN', user, after={'yyyymm': yyyymm, 'kind': kind, 'reason': reason})


# ---- 2권 8장: 지출 결의 ----

@transaction.atomic
def create_expense(day, payee, title, amount, user, account_code='830'):
    from .models import Expense
    if amount <= 0:
        raise BusinessError('금액은 0보다 커야 합니다.')
    e = Expense.objects.create(doc_no=next_doc_no('EX', day), expense_date=day, payee=payee, title=title,
                               amount=amount, account_code=account_code, created_by=user, updated_by=user, dept=user.department,
                               dept_name=user.department.name if user.department_id else '')
    audit(user, 'CREATE', e, after={'doc_no': e.doc_no, 'amount': amount})
    return e


def _expense_change(pk, allowed, new, user, action):
    from .models import Expense
    e = Expense.objects.select_for_update().get(pk=pk)
    if e.status not in allowed:
        raise BusinessError(f'{e.get_status_display()} 상태에서는 할 수 없습니다.')
    before = e.status
    e.status, e.updated_by = new, user
    e.save(update_fields=['status', 'updated_by', 'updated_at'])
    audit(user, action, e, before={'status': before}, after={'status': new})
    return e


def submit_expense(pk, user):
    return _expense_change(pk, ['DRAFT', 'REJECTED'], 'SUBMITTED', user, 'SUBMIT')


def approve_expense(pk, user):
    return _expense_change(pk, ['SUBMITTED'], 'APPROVED', user, 'APPROVE')


def reject_expense(pk, user):
    return _expense_change(pk, ['SUBMITTED'], 'REJECTED', user, 'REJECT')


def recall_expense(pk, user):
    return _expense_change(pk, ['SUBMITTED'], 'DRAFT', user, 'RECALL')


@transaction.atomic
def pay_expense(pk, day, user, method_code='BANK'):
    """승인된 지출 결의를 지급한다. 행 잠금 + payment 칸(1:1)으로 두 번 지급되지 않는다."""
    from .models import Expense
    e = Expense.objects.select_for_update().get(pk=pk)
    if e.status != 'APPROVED':
        raise BusinessError(f'{e.get_status_display()} 상태의 지출 결의는 지급할 수 없습니다.')
    ensure_period_open(day)
    p = Payment.objects.create(doc_no=next_doc_no('PY', day), kind='OUT', partner=e.payee, paid_date=day,
                               amount=e.amount, method_code=method_code, memo=f'지출 결의 {e.doc_no} {e.title}',
                               purpose='EXPENSE', created_by=user, updated_by=user)
    e.payment, e.status, e.updated_by = p, 'PAID', user
    e.save(update_fields=['payment', 'status', 'updated_by', 'updated_at'])
    audit(user, 'PAYMENT', p, after={'expense': e.doc_no, 'amount': e.amount})
    from accounting.rules import on_payment
    on_payment(p, user, expense_account=e.account_code)
    return p


# ---- 2권 10장: 선입금·선지급 ----

def advances(partner):
    """아직 전표에 맞추지 않은 거래 대금(선입금·선지급)."""
    def left(kind):
        return sum(p.amount - p.allocated - p.refunded
                   for p in Payment.objects.filter(partner=partner, kind=kind, purpose='TRADE'))
    return {'received': left('IN'), 'paid': left('OUT')}


@transaction.atomic
def unallocate(alloc_id, day, user):
    """배분 취소: 원래 줄은 그대로 두고 음수 줄을 더한다. 마감한 달이면 거부."""
    ensure_period_open(day)
    a = PaymentAllocation.objects.select_related('payment').get(pk=alloc_id)
    p = Payment.objects.select_for_update().get(pk=a.payment_id)      # 결제 → 전표 순서(allocate 와 같게)
    v = TradeVoucher.objects.select_for_update().get(pk=a.voucher_id)
    if day < (a.alloc_date or p.paid_date):
        raise BusinessError(f'취소일은 맞춘 날({a.alloc_date or p.paid_date})보다 앞설 수 없습니다.')
    if a.amount < 0:
        raise BusinessError('취소 줄은 다시 취소할 수 없습니다.')
    if PaymentAllocation.objects.filter(reverses=a).exists():
        raise BusinessError('이미 취소한 배분입니다.')
    PaymentAllocation.objects.create(payment=p, voucher=v, amount=-a.amount, alloc_date=day, reverses=a)
    p.allocated -= a.amount
    p.save(update_fields=['allocated'])
    v.paid -= a.amount
    v.save(update_fields=['paid'])
    audit(user, 'UNALLOCATE', p, after={'voucher': v.pk, 'amount': -a.amount})
    return v


@transaction.atomic
def refund(payment_id, amount, day, user, method_code='BANK'):
    """남은 선입금을 고객에게 돌려주거나(OUT), 남은 선지급을 매입처에서 돌려받는다(IN)."""
    ensure_period_open(day)
    p = Payment.objects.select_for_update().get(pk=payment_id)
    if p.purpose != 'TRADE':
        raise BusinessError('거래 대금만 환급할 수 있습니다.')
    if day < p.paid_date:
        raise BusinessError(f'환급일은 결제일({p.paid_date})보다 앞설 수 없습니다.')
    left = p.amount - p.allocated - p.refunded
    if amount <= 0 or amount > left:
        raise BusinessError(f'돌려줄 수 있는 금액({left:,}원)을 넘습니다.')
    r = Payment.objects.create(doc_no=next_doc_no('PY', day), kind='OUT' if p.kind == 'IN' else 'IN',
                               partner=p.partner, paid_date=day, amount=amount, method_code=method_code,
                               memo=f'{p.doc_no} 환급', purpose='REFUND', refund_of=p,
                               created_by=user, updated_by=user)
    p.refunded += amount
    p.save(update_fields=['refunded'])
    audit(user, 'REFUND', r, after={'of': p.doc_no, 'amount': amount})
    from accounting.rules import on_payment
    on_payment(r, user)
    return r
