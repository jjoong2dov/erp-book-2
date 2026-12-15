from django.db import models
from django.db.models import F, Q

from common.models import DeptStamped, Stamped


class TradeVoucher(Stamped):
    """거래 전표(매입·매출). 입고·출고·반품을 확정하면 자동으로 한 장 생긴다.
    회계(복식부기) 전표가 아니다. 2권에서 이 전표를 분개로 바꾼다.
    반품 전표는 금액이 음수다."""
    PURCHASE, SALES = 'PURCHASE', 'SALES'
    doc_no = models.CharField(max_length=20, unique=True)
    kind = models.CharField(max_length=8, choices=[(PURCHASE, '매입'), (SALES, '매출')])
    partner = models.ForeignKey('masters.Partner', on_delete=models.PROTECT, related_name='vouchers')
    voucher_date = models.DateField()
    source_type = models.CharField(max_length=10)  # RECEIPT SHIPMENT RETURN
    source_id = models.BigIntegerField()
    supply_amount = models.BigIntegerField()
    vat = models.BigIntegerField()
    total = models.BigIntegerField()
    paid = models.BigIntegerField(default=0, db_default=0)  # 배분된 수금·지급 합계(부호는 total 과 같음)

    @property
    def outstanding(self):
        return self.total - self.paid

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['source_type', 'source_id'], name='uq_voucher_source'),
            models.CheckConstraint(condition=Q(total=F('supply_amount') + F('vat')), name='ck_voucher_total'),
            models.CheckConstraint(condition=(Q(total__gte=0) & Q(paid__gte=0) & Q(paid__lte=F('total'))) |
                                             (Q(total__lt=0) & Q(paid__lte=0) & Q(paid__gte=F('total'))),
                                   name='ck_voucher_paid'),
        ]
        indexes = [models.Index(fields=['partner', 'kind', 'voucher_date'], name='ix_voucher_partner')]


class Payment(Stamped):
    """수금(IN: 매출처에서 받음)·지급(OUT: 매입처에 줌)."""
    IN, OUT = 'IN', 'OUT'
    doc_no = models.CharField(max_length=20, unique=True)
    kind = models.CharField(max_length=3, choices=[(IN, '수금'), (OUT, '지급')])
    partner = models.ForeignKey('masters.Partner', on_delete=models.PROTECT, related_name='payments')
    paid_date = models.DateField()
    amount = models.BigIntegerField()
    method_code = models.CharField(max_length=10, default='BANK', db_default='BANK')  # 공통 코드 PAY_METHOD
    allocated = models.BigIntegerField(default=0, db_default=0)
    memo = models.CharField(max_length=200, blank=True)
    # 2권 8장: 거래 대금(TRADE)인가, 지출 결의로 나간 돈(EXPENSE)인가.
    # 지출은 매입 전표에 맞추는 돈이 아니므로 거래처 잔액·선지급(10장) 계산에서 빠져야 한다.
    purpose = models.CharField(max_length=8, default='TRADE', db_default='TRADE')
    # 2권 10장: 남은 선입금·선지급을 돌려준 금액, 그리고 돌려준 돈이면 원래 결제
    refunded = models.BigIntegerField(default=0, db_default=0)
    refund_of = models.ForeignKey('self', on_delete=models.PROTECT, null=True, blank=True, related_name='refunds')

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(purpose='TRADE', refund_of__isnull=True) |
                                   Q(purpose='EXPENSE', kind='OUT', allocated=0, refunded=0, refund_of__isnull=True) |
                                   Q(purpose='REFUND', allocated=0, refunded=0, refund_of__isnull=False),
                                   name='ck_payment_purpose'),
            models.CheckConstraint(condition=Q(refunded__gte=0) & Q(refunded__lte=F('amount') - F('allocated')),
                                   name='ck_payment_refunded'),
            models.CheckConstraint(condition=Q(amount__gt=0), name='ck_payment_amount'),
            models.CheckConstraint(condition=Q(allocated__gte=0) & Q(allocated__lte=F('amount')),
                                   name='ck_payment_allocated'),
        ]


class PaymentAllocation(models.Model):
    """수금·지급을 어느 전표에 얼마나 맞췄나. 부분 결제는 여러 줄로."""
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name='allocations')
    voucher = models.ForeignKey(TradeVoucher, on_delete=models.PROTECT, related_name='allocations')
    amount = models.BigIntegerField()
    # 2권 10장: 배분한 날(마감 검사에 쓴다)과, 배분 취소 줄이면 취소한 원래 줄
    alloc_date = models.DateField(null=True, blank=True)
    reverses = models.OneToOneField('self', on_delete=models.PROTECT, null=True, blank=True, related_name='reversal')

    class Meta:
        # 배분은 고치지 않는다. 취소는 같은 금액의 음수 줄(reverses 로 원래 줄을 가리킴)을 하나 더 넣는다.
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0, reverses__isnull=True) |
                                              Q(amount__lt=0, reverses__isnull=False), name='ck_alloc_amount')]


class PartnerOpeningBalance(Stamped):
    """시스템을 쓰기 전의 미수금(RECV)·미지급금(PAY)."""
    partner = models.ForeignKey('masters.Partner', on_delete=models.PROTECT)
    kind = models.CharField(max_length=4, choices=[('RECV', '미수금'), ('PAY', '미지급금')])
    amount = models.BigIntegerField()
    as_of = models.DateField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['partner', 'kind'], name='uq_partner_opening')]


class PeriodClose(models.Model):
    """월 마감. 마감한 달의 날짜로는 새 거래를 확정할 수 없다.
    2권 13장: 마감 종류(kind)를 나눈다. 업무(TRADE: 재고·거래·결제) → 근태(ATTEND) → 급여(PAYROLL) → 회계(BOOKS).
    1권의 마감은 모두 TRADE 다."""
    TRADE, ATTEND, PAYROLL, BOOKS = 'TRADE', 'ATTEND', 'PAYROLL', 'BOOKS'
    KINDS = [(TRADE, '업무'), (ATTEND, '근태'), (PAYROLL, '급여'), (BOOKS, '회계')]
    yyyymm = models.CharField(max_length=6)
    kind = models.CharField(max_length=8, choices=KINDS, default=TRADE, db_default=TRADE)
    closed_at = models.DateTimeField(auto_now_add=True)
    closed_by = models.ForeignKey('accounts.User', on_delete=models.PROTECT, related_name='+')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['yyyymm', 'kind'], name='uq_period_close'),
                       models.CheckConstraint(condition=Q(kind__in=['TRADE', 'ATTEND', 'PAYROLL', 'BOOKS']),
                                              name='ck_period_close_kind')]


class Expense(Stamped, DeptStamped):
    """2권 8장: 지출 결의. 결재가 끝나면 재무팀이 지급한다(지급은 한 번만: payment 가 하나뿐)."""
    DRAFT, SUBMITTED, APPROVED, REJECTED, PAID, CANCELED = 'DRAFT', 'SUBMITTED', 'APPROVED', 'REJECTED', 'PAID', 'CANCELED'
    STATUSES = [(DRAFT, '작성'), (SUBMITTED, '결재 중'), (APPROVED, '승인'), (REJECTED, '반려'),
                (PAID, '지급 완료'), (CANCELED, '취소')]
    doc_no = models.CharField(max_length=20, unique=True)
    expense_date = models.DateField()
    payee = models.ForeignKey('masters.Partner', on_delete=models.PROTECT, related_name='expenses')
    title = models.CharField(max_length=100)
    amount = models.BigIntegerField()
    status = models.CharField(max_length=10, choices=STATUSES, default=DRAFT, db_default=DRAFT)
    payment = models.OneToOneField(Payment, on_delete=models.PROTECT, null=True, blank=True, related_name='expense')
    account_code = models.CharField(max_length=10, default='830', db_default='830')   # 12장: 비용 계정(소모품비 등)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name='ck_expense_amount'),
            models.CheckConstraint(condition=Q(status__in=['DRAFT', 'SUBMITTED', 'APPROVED', 'REJECTED', 'PAID',
                                                           'CANCELED']), name='ck_expense_status'),
            models.CheckConstraint(condition=Q(status='PAID', payment__isnull=False) |
                                   (~Q(status='PAID') & Q(payment__isnull=True)), name='ck_expense_paid'),
        ]
