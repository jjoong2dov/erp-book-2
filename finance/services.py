import re

from django.db import connection, transaction
from django.db.models import Sum

from common.services import BusinessError, audit, next_doc_no

from .models import Payment, PaymentAllocation, PartnerOpeningBalance, PeriodClose, TradeVoucher

VAT_RATE = 10  # 부가가치세 10%, 원 미만 버림


def ensure_period_open(day):
    """확정 함수의 트랜잭션 안에서 부른다. 마감 테이블에 SHARE 잠금을 걸어 두므로,
    확정이 끝날 때까지 마감(close_period)이 기다리고, 마감 중에 시작한 확정은 마감이 끝난 뒤 본다."""
    from django.db import connection
    with connection.cursor() as c:
        c.execute('LOCK TABLE finance_periodclose IN SHARE MODE')
    if PeriodClose.objects.filter(yyyymm__gte=day.strftime('%Y%m')).exists():
        raise BusinessError(f'{day:%Y-%m} 은(는) 마감된 기간입니다.')


def make_voucher(kind, partner, day, source_type, source_id, supply, user):
    """입고·출고·반품 확정 안에서 부른다. 같은 원문서로 두 번 만들면 DB 유일 조건이 막는다."""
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
    return p


@transaction.atomic
def allocate(payment_id, voucher_id, amount, user):
    """수금·지급을 전표에 맞춘다. 남은 금액보다 많이 맞출 수 없다."""
    p = Payment.objects.select_for_update().get(pk=payment_id)
    v = TradeVoucher.objects.select_for_update().get(pk=voucher_id)
    want = 'SALES' if p.kind == 'IN' else 'PURCHASE'
    if v.kind != want or v.partner_id != p.partner_id:
        raise BusinessError('거래처나 종류가 맞지 않는 전표입니다.')
    if v.total <= 0:
        raise BusinessError('반품 전표에는 맞출 수 없습니다. 원래 전표와 상계하세요.')
    if amount <= 0 or amount > p.amount - p.allocated:
        raise BusinessError(f'남은 결제 금액({p.amount - p.allocated:,}원)을 넘습니다.')
    if amount > v.total - v.paid:
        raise BusinessError(f'전표의 남은 금액({v.total - v.paid:,}원)을 넘습니다.')
    PaymentAllocation.objects.create(payment=p, voucher=v, amount=amount)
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
    recv = (ob.get('RECV', 0) + s(TradeVoucher.objects.filter(partner=partner, kind='SALES'), 'total')
            - s(Payment.objects.filter(partner=partner, kind='IN'), 'amount'))
    pay = (ob.get('PAY', 0) + s(TradeVoucher.objects.filter(partner=partner, kind='PURCHASE'), 'total')
           - s(Payment.objects.filter(partner=partner, kind='OUT', purpose='TRADE'), 'amount'))
    return {'receivable': recv, 'payable': pay}


@transaction.atomic
def close_period(yyyymm, user):
    """월 마감. INSERT 는 진행 중인 확정(SHARE 잠금)이 모두 끝날 때까지 기다린다."""
    if not re.fullmatch(r'[0-9]{6}', yyyymm) or int(yyyymm[:4]) < 1 or not 1 <= int(yyyymm[4:]) <= 12:
        raise BusinessError('마감할 달이 올바르지 않습니다.')
    # 마감끼리도 줄을 세운다. 이 잠금은 자기 자신과, 확정 쪽의 SHARE 잠금과 모두 부딪친다.
    with connection.cursor() as c:
        c.execute('LOCK TABLE finance_periodclose IN SHARE ROW EXCLUSIVE MODE')
    if PeriodClose.objects.filter(yyyymm__gte=yyyymm).exists():
        raise BusinessError(f'{yyyymm[:4]}-{yyyymm[4:]} 은(는) 이미 마감되었습니다.')
    PeriodClose.objects.create(yyyymm=yyyymm, closed_by=user)


# ---- 2권 8장: 지출 결의 ----

@transaction.atomic
def create_expense(day, payee, title, amount, user):
    from .models import Expense
    if amount <= 0:
        raise BusinessError('금액은 0보다 커야 합니다.')
    e = Expense.objects.create(doc_no=next_doc_no('EX', day), expense_date=day, payee=payee, title=title,
                               amount=amount, created_by=user, updated_by=user, dept=user.department,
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
    return p
