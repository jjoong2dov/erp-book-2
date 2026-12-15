from django.db import models
from django.db.models import F, Q

from common.models import DeptStamped, Stamped
from masters.models import Item, Partner, Warehouse


class SalesOrder(Stamped, DeptStamped):
    DRAFT, CONFIRMED, CLOSED, CANCELED = 'DRAFT', 'CONFIRMED', 'CLOSED', 'CANCELED'
    STATUSES = [(DRAFT, '작성'), (CONFIRMED, '확정'), (CLOSED, '마감'), (CANCELED, '취소')]
    doc_no = models.CharField(max_length=20, unique=True)
    partner = models.ForeignKey(Partner, on_delete=models.PROTECT, related_name='sales_orders')
    partner_name = models.CharField(max_length=100)  # 거래 당시 이름
    order_date = models.DateField()
    status = models.CharField(max_length=10, choices=STATUSES, default=DRAFT, db_default=DRAFT)
    total = models.BigIntegerField(default=0, db_default=0)
    memo = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(status__in=['DRAFT', 'CONFIRMED', 'CLOSED', 'CANCELED']),
                                   name='ck_so_status'),
            models.CheckConstraint(condition=Q(total__gte=0), name='ck_so_total'),
        ]
        indexes = [models.Index(fields=['status', 'order_date'], name='ix_so_status_date')]


class SalesOrderLine(models.Model):
    order = models.ForeignKey(SalesOrder, on_delete=models.CASCADE, related_name='lines')
    line_no = models.PositiveSmallIntegerField()
    item = models.ForeignKey(Item, on_delete=models.PROTECT)
    item_name = models.CharField(max_length=100)
    unit_code = models.CharField(max_length=10)
    qty = models.BigIntegerField()
    price = models.BigIntegerField()
    amount = models.BigIntegerField()
    shipped_qty = models.BigIntegerField(default=0, db_default=0)

    @property
    def remaining(self):
        return self.qty - self.shipped_qty

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['order', 'line_no'], name='uq_so_line'),
            models.CheckConstraint(condition=Q(qty__gt=0), name='ck_so_line_qty'),
            models.CheckConstraint(condition=Q(price__gte=0), name='ck_so_line_price'),
            models.CheckConstraint(condition=Q(amount=F('qty') * F('price')), name='ck_so_line_amount'),
            models.CheckConstraint(condition=Q(shipped_qty__gte=0) & Q(shipped_qty__lte=F('qty')),
                                   name='ck_so_line_shipped'),
        ]


class Shipment(Stamped):
    DRAFT, CONFIRMED, CANCELED = 'DRAFT', 'CONFIRMED', 'CANCELED'
    doc_no = models.CharField(max_length=20, unique=True)
    order = models.ForeignKey(SalesOrder, on_delete=models.PROTECT, related_name='shipments')
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT)
    shipped_date = models.DateField()
    status = models.CharField(max_length=10, default=DRAFT, db_default=DRAFT,
                              choices=[(DRAFT, '작성'), (CONFIRMED, '확정'), (CANCELED, '취소')])
    total = models.BigIntegerField(default=0, db_default=0)

    class Meta:
        constraints = [models.CheckConstraint(
            condition=Q(status__in=['DRAFT', 'CONFIRMED', 'CANCELED']), name='ck_shipment_status')]


class ShipmentLine(models.Model):
    shipment = models.ForeignKey(Shipment, on_delete=models.CASCADE, related_name='lines')
    order_line = models.ForeignKey(SalesOrderLine, on_delete=models.PROTECT,
                                   related_name='shipment_lines')
    item = models.ForeignKey(Item, on_delete=models.PROTECT)
    qty = models.BigIntegerField()
    unit_cost = models.DecimalField(max_digits=18, decimal_places=4)  # 출고 당시 이동평균 단가
    amount = models.BigIntegerField()
    returned_qty = models.BigIntegerField(default=0, db_default=0)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(qty__gt=0), name='ck_shipment_line_qty'),
            models.CheckConstraint(condition=Q(returned_qty__gte=0) & Q(returned_qty__lte=F('qty')),
                                   name='ck_shipment_line_returned'),
        ]
