from django.db import models
from django.db.models import F, Q

from common.models import DeptStamped, Stamped
from masters.models import Item, Partner, Warehouse


class PurchaseOrder(Stamped, DeptStamped):
    DRAFT, SUBMITTED, APPROVED, REJECTED, CLOSED, CANCELED = (
        'DRAFT', 'SUBMITTED', 'APPROVED', 'REJECTED', 'CLOSED', 'CANCELED')
    STATUSES = [(DRAFT, '작성'), (SUBMITTED, '결재 중'), (APPROVED, '확정'),
                (REJECTED, '반려'), (CLOSED, '마감'), (CANCELED, '취소')]
    doc_no = models.CharField(max_length=20, unique=True)
    partner = models.ForeignKey(Partner, on_delete=models.PROTECT, related_name='purchase_orders')
    partner_name = models.CharField(max_length=100)  # 거래 당시 이름
    order_date = models.DateField()
    status = models.CharField(max_length=10, choices=STATUSES, default=DRAFT, db_default=DRAFT)
    total = models.BigIntegerField(default=0, db_default=0)
    memo = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(status__in=['DRAFT', 'SUBMITTED', 'APPROVED',
                                                           'REJECTED', 'CLOSED', 'CANCELED']),
                                   name='ck_po_status'),
            models.CheckConstraint(condition=Q(total__gte=0), name='ck_po_total'),
        ]
        indexes = [models.Index(fields=['status', 'order_date'], name='ix_po_status_date')]


class PurchaseOrderLine(models.Model):
    order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name='lines')
    line_no = models.PositiveSmallIntegerField()
    item = models.ForeignKey(Item, on_delete=models.PROTECT)
    item_name = models.CharField(max_length=100)
    unit_code = models.CharField(max_length=10)
    qty = models.BigIntegerField()
    price = models.BigIntegerField()
    amount = models.BigIntegerField()
    received_qty = models.BigIntegerField(default=0, db_default=0)
    # 2권 8장: 구매 요청에서 넘어온 줄이면 그 요청 줄
    request_line = models.ForeignKey('PurchaseRequestLine', on_delete=models.PROTECT, null=True, blank=True,
                                     related_name='order_lines')

    @property
    def remaining(self):
        return self.qty - self.received_qty

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['order', 'line_no'], name='uq_po_line'),
            models.CheckConstraint(condition=Q(qty__gt=0), name='ck_po_line_qty'),
            models.CheckConstraint(condition=Q(price__gte=0), name='ck_po_line_price'),
            models.CheckConstraint(condition=Q(amount=F('qty') * F('price')), name='ck_po_line_amount'),
            models.CheckConstraint(condition=Q(received_qty__gte=0) & Q(received_qty__lte=F('qty')),
                                   name='ck_po_line_received'),
        ]


class Receipt(Stamped):
    DRAFT, CONFIRMED, CANCELED = 'DRAFT', 'CONFIRMED', 'CANCELED'
    doc_no = models.CharField(max_length=20, unique=True)
    order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name='receipts')
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT)
    received_date = models.DateField()
    status = models.CharField(max_length=10, default=DRAFT, db_default=DRAFT,
                              choices=[(DRAFT, '작성'), (CONFIRMED, '확정'), (CANCELED, '취소')])
    total = models.BigIntegerField(default=0, db_default=0)

    class Meta:
        constraints = [models.CheckConstraint(
            condition=Q(status__in=['DRAFT', 'CONFIRMED', 'CANCELED']), name='ck_receipt_status')]


class ReceiptLine(models.Model):
    receipt = models.ForeignKey(Receipt, on_delete=models.CASCADE, related_name='lines')
    order_line = models.ForeignKey(PurchaseOrderLine, on_delete=models.PROTECT,
                                   related_name='receipt_lines')
    item = models.ForeignKey(Item, on_delete=models.PROTECT)
    qty = models.BigIntegerField()
    unit_cost = models.BigIntegerField()  # 발주 단가(원)
    amount = models.BigIntegerField()
    returned_qty = models.BigIntegerField(default=0, db_default=0)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(qty__gt=0), name='ck_receipt_line_qty'),
            models.CheckConstraint(condition=Q(returned_qty__gte=0) & Q(returned_qty__lte=F('qty')),
                                   name='ck_receipt_line_returned'),
        ]


class PurchaseRequest(Stamped, DeptStamped):
    """2권 8장: 구매 요청. 현업 부서가 "이것이 필요하다"고 올리고, 결재가 끝나면 구매팀이 발주로 바꾼다."""
    DRAFT, SUBMITTED, APPROVED, REJECTED, CLOSED, CANCELED = (
        'DRAFT', 'SUBMITTED', 'APPROVED', 'REJECTED', 'CLOSED', 'CANCELED')
    STATUSES = [(DRAFT, '작성'), (SUBMITTED, '결재 중'), (APPROVED, '승인'), (REJECTED, '반려'),
                (CLOSED, '발주 완료'), (CANCELED, '취소')]
    doc_no = models.CharField(max_length=20, unique=True)
    request_date = models.DateField()
    need_by = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default=DRAFT, db_default=DRAFT)
    est_total = models.BigIntegerField(default=0, db_default=0)   # 어림 금액(결재선 규칙을 고를 때)
    memo = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(status__in=['DRAFT', 'SUBMITTED', 'APPROVED', 'REJECTED',
                                                                      'CLOSED', 'CANCELED']), name='ck_pr_status'),
                       models.CheckConstraint(condition=Q(est_total__gte=0), name='ck_pr_est_total')]


class PurchaseRequestLine(models.Model):
    request = models.ForeignKey(PurchaseRequest, on_delete=models.CASCADE, related_name='lines')
    line_no = models.PositiveSmallIntegerField()
    item = models.ForeignKey(Item, on_delete=models.PROTECT)
    item_name = models.CharField(max_length=100)
    qty = models.BigIntegerField()
    est_price = models.BigIntegerField(default=0)
    ordered_qty = models.BigIntegerField(default=0, db_default=0)   # 발주로 넘어간 수량

    @property
    def remaining(self):
        return self.qty - self.ordered_qty

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['request', 'line_no'], name='uq_pr_line'),
            models.CheckConstraint(condition=Q(qty__gt=0), name='ck_pr_line_qty'),
            models.CheckConstraint(condition=Q(ordered_qty__gte=0) & Q(ordered_qty__lte=F('qty')),
                                   name='ck_pr_line_ordered'),
        ]
