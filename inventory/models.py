from django.db import models
from django.db.models import F, Q

from common.models import Stamped
from masters.models import Item, Warehouse


class StockBalance(models.Model):
    """품목·창고별 현재 재고. 입출고는 반드시 이 행을 잠근 뒤 바꾼다."""
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name='balances')
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name='balances')
    qty = models.BigIntegerField(default=0, db_default=0)
    amount = models.BigIntegerField(default=0, db_default=0)  # 재고 금액(원)
    avg_cost = models.DecimalField(max_digits=18, decimal_places=4, default=0, db_default=0)  # 이동평균 단가

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['item', 'warehouse'], name='uq_stock_balance'),
            models.CheckConstraint(condition=Q(qty__gte=0), name='ck_stock_nonneg'),
            models.CheckConstraint(condition=Q(amount__gte=0), name='ck_stock_amount_nonneg'),
        ]


class StockLedger(models.Model):
    """재고 원장. 모든 움직임이 한 줄씩 쌓인다. 고치거나 지우지 않는다."""
    OPEN, RECEIPT, SHIP, SALES_RET, PURCH_RET, ADJUST = (
        'OPEN', 'RECEIPT', 'SHIP', 'SRET', 'PRET', 'ADJ')
    MOVE_OUT, MOVE_IN = 'MVOUT', 'MVIN'      # 2권 9장: 창고 이동 한 줄이 원장 두 줄(나감·들어옴)
    ASM_OUT, ASM_IN = 'ASOUT', 'ASIN'        # 2권 18장: 조립 자재 나감·완성품 들어옴
    SOURCES = [(OPEN, '기초'), (RECEIPT, '입고'), (SHIP, '출고'), (SALES_RET, '판매 반품'),
               (PURCH_RET, '구매 반품'), (ADJUST, '조정'), (MOVE_OUT, '이동 나감'), (MOVE_IN, '이동 들어옴'),
               (ASM_OUT, '조립 투입'), (ASM_IN, '조립 완성')]
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name='ledger')
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name='ledger')
    moved_at = models.DateTimeField()
    qty = models.BigIntegerField()  # 들어오면 +, 나가면 -
    unit_cost = models.DecimalField(max_digits=18, decimal_places=4)
    amount = models.BigIntegerField()  # 들어오면 +, 나가면 -
    balance_qty = models.BigIntegerField()  # 이 줄 반영 뒤 잔량
    balance_amount = models.BigIntegerField()
    source_type = models.CharField(max_length=7, choices=SOURCES)
    source_line_id = models.BigIntegerField()  # 원문서 품목 줄 id
    created_by = models.ForeignKey('accounts.User', on_delete=models.PROTECT, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=~Q(qty=0), name='ck_ledger_qty_nonzero'),
            # 같은 원문서 줄이 원장에 두 번 들어가지 않게(중복 확정 방지의 마지막 벽)
            models.UniqueConstraint(fields=['source_type', 'source_line_id'], name='uq_ledger_source'),
        ]
        indexes = [models.Index(fields=['item', 'warehouse', 'id'], name='ix_ledger_item'),
                   # 16장: 기간으로 원장을 찾는 조회(수불부의 기간 부분, 기간 원장)
                   models.Index(fields=['moved_at'], name='ix_ledger_moved_at')]


class StockOpening(Stamped):
    """기초 재고. 시스템을 처음 쓰는 날의 실제 재고."""
    item = models.ForeignKey(Item, on_delete=models.PROTECT)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT)
    qty = models.BigIntegerField()
    unit_cost = models.DecimalField(max_digits=18, decimal_places=4)
    posted = models.BooleanField(default=False, db_default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['item', 'warehouse'], name='uq_stock_opening'),
            models.CheckConstraint(condition=Q(qty__gt=0), name='ck_opening_qty'),
        ]


class ReturnDoc(Stamped):
    """반품. 판매 반품은 원출고 줄을, 구매 반품은 원입고 줄을 반드시 가리킨다."""
    SALES, PURCHASE = 'SALES', 'PURCHASE'
    DRAFT, CONFIRMED = 'DRAFT', 'CONFIRMED'
    doc_no = models.CharField(max_length=20, unique=True)
    kind = models.CharField(max_length=8, choices=[(SALES, '판매 반품'), (PURCHASE, '구매 반품')])
    partner = models.ForeignKey('masters.Partner', on_delete=models.PROTECT)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT)
    return_date = models.DateField()
    status = models.CharField(max_length=10, default=DRAFT, db_default=DRAFT,
                              choices=[(DRAFT, '작성'), (CONFIRMED, '확정')])
    reason = models.CharField(max_length=200)
    total = models.BigIntegerField(default=0, db_default=0)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(kind__in=['SALES', 'PURCHASE']),
                                              name='ck_return_kind')]


class ReturnLine(models.Model):
    doc = models.ForeignKey(ReturnDoc, on_delete=models.CASCADE, related_name='lines')
    item = models.ForeignKey(Item, on_delete=models.PROTECT)
    shipment_line = models.ForeignKey('sales.ShipmentLine', on_delete=models.PROTECT,
                                      null=True, blank=True, related_name='return_lines')
    receipt_line = models.ForeignKey('purchase.ReceiptLine', on_delete=models.PROTECT,
                                     null=True, blank=True, related_name='return_lines')
    qty = models.BigIntegerField()
    price = models.BigIntegerField(default=0, db_default=0)  # 거래처에 돌려주거나 받을 단가(원)
    unit_cost = models.DecimalField(max_digits=18, decimal_places=4, default=0, db_default=0)
    cost_amount = models.BigIntegerField(default=0, db_default=0)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(qty__gt=0), name='ck_return_line_qty'),
            # 둘 중 정확히 하나만 가리킨다
            models.CheckConstraint(
                condition=(Q(shipment_line__isnull=False) & Q(receipt_line__isnull=True)) |
                          (Q(shipment_line__isnull=True) & Q(receipt_line__isnull=False)),
                name='ck_return_line_source'),
        ]


class StockAdjustment(Stamped):
    doc_no = models.CharField(max_length=20, unique=True)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT)
    adjust_date = models.DateField()
    reason_code = models.CharField(max_length=20)  # 공통 코드 ADJ_REASON: 파손, 분실, 실사 차이 ...
    memo = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=10, default='DRAFT', db_default='DRAFT')


class AdjustmentLine(models.Model):
    adjustment = models.ForeignKey(StockAdjustment, on_delete=models.CASCADE, related_name='lines')
    item = models.ForeignKey(Item, on_delete=models.PROTECT)
    qty = models.BigIntegerField()  # +늘림 / -줄임
    unit_cost = models.DecimalField(max_digits=18, decimal_places=4, default=0, db_default=0)
    amount = models.BigIntegerField(default=0, db_default=0)

    class Meta:
        constraints = [models.CheckConstraint(condition=~Q(qty=0), name='ck_adj_line_qty')]


class StockCount(Stamped):
    """재고 실사. 진행 중(OPEN)인 창고는 입출고를 막는다."""
    OPEN, CONFIRMED = 'OPEN', 'CONFIRMED'
    doc_no = models.CharField(max_length=20, unique=True)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT)
    count_date = models.DateField()
    status = models.CharField(max_length=10, default=OPEN, db_default=OPEN)
    adjustment = models.OneToOneField(StockAdjustment, on_delete=models.PROTECT, null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['warehouse'], condition=Q(status='OPEN'),
                                               name='uq_one_open_count_per_wh')]


class StockCountLine(models.Model):
    count = models.ForeignKey(StockCount, on_delete=models.CASCADE, related_name='lines')
    item = models.ForeignKey(Item, on_delete=models.PROTECT)
    book_qty = models.BigIntegerField()
    counted_qty = models.BigIntegerField(null=True, blank=True)

    @property
    def diff(self):
        return None if self.counted_qty is None else self.counted_qty - self.book_qty

    class Meta:
        constraints = [models.UniqueConstraint(fields=['count', 'item'], name='uq_count_item')]


class StockTransfer(Stamped):
    """2권 9장: 창고 이동(즉시). 보내는 창고 나감 + 받는 창고 들어옴을 한 트랜잭션으로 확정한다."""
    doc_no = models.CharField(max_length=20, unique=True)
    from_wh = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name='+')
    to_wh = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name='+')
    transfer_date = models.DateField()
    memo = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=~Q(from_wh=F('to_wh')), name='ck_transfer_two_wh')]


class TransferLine(models.Model):
    transfer = models.ForeignKey(StockTransfer, on_delete=models.CASCADE, related_name='lines')
    item = models.ForeignKey(Item, on_delete=models.PROTECT)
    qty = models.BigIntegerField()
    unit_cost = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    amount = models.BigIntegerField(default=0)     # 보내는 창고에서 빠진 금액 = 받는 창고에 들어간 금액

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(qty__gt=0), name='ck_transfer_line_qty')]


# ---- 2권 18장: 조립 ----

class Bom(Stamped):
    """자재 명세서(한 단계). 고치지 않고 새 버전을 만든다: 이미 만든 조립 지시가 어느 구성이었는지 남아야 한다."""
    product = models.ForeignKey(Item, on_delete=models.PROTECT, related_name='boms')
    version = models.PositiveSmallIntegerField()
    is_active = models.BooleanField(default=True, db_default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['product', 'version'], name='uq_bom_version'),
                       models.UniqueConstraint(fields=['product'], condition=Q(is_active=True), name='uq_bom_active')]


class BomLine(models.Model):
    bom = models.ForeignKey(Bom, on_delete=models.CASCADE, related_name='lines')
    component = models.ForeignKey(Item, on_delete=models.PROTECT, related_name='+')
    qty = models.BigIntegerField()          # 완성품 1개에 드는 수량

    class Meta:
        constraints = [models.UniqueConstraint(fields=['bom', 'component'], name='uq_bom_component'),
                       models.CheckConstraint(condition=Q(qty__gt=0), name='ck_bom_qty')]


class AssemblyOrder(Stamped):
    """조립 지시. 완료하면 자재가 나가고 완성품이 들어온다(한 트랜잭션, 지시 수량 전부 한 번에)."""
    DRAFT, DONE, CANCELED = 'DRAFT', 'DONE', 'CANCELED'
    doc_no = models.CharField(max_length=20, unique=True)
    bom = models.ForeignKey(Bom, on_delete=models.PROTECT)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT)
    qty = models.BigIntegerField()
    work_date = models.DateField()
    status = models.CharField(max_length=10, default=DRAFT, db_default=DRAFT,
                              choices=[(DRAFT, '지시'), (DONE, '완료'), (CANCELED, '취소')])
    amount = models.BigIntegerField(default=0, db_default=0)     # 완성품 원가 = 투입 자재 원가 합

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(qty__gt=0), name='ck_assembly_qty'),
                       models.CheckConstraint(condition=Q(status__in=['DRAFT', 'DONE', 'CANCELED']),
                                              name='ck_assembly_status')]


class AssemblyLine(models.Model):
    """실제로 투입한 자재 한 줄(완료할 때 만든다)."""
    order = models.ForeignKey(AssemblyOrder, on_delete=models.PROTECT, related_name='lines')
    component = models.ForeignKey(Item, on_delete=models.PROTECT, related_name='+')
    qty = models.BigIntegerField()
    unit_cost = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    amount = models.BigIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['order', 'component'], name='uq_assembly_component'),
                       models.CheckConstraint(condition=Q(qty__gt=0), name='ck_assembly_line_qty')]
