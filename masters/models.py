from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateRangeField, RangeOperators
from django.db import models
from django.db.models import Q

from common.models import Stamped


class Partner(Stamped):
    BUY, SELL, BOTH = 'BUY', 'SELL', 'BOTH'
    TYPES = [(BUY, '매입처'), (SELL, '매출처'), (BOTH, '매입·매출')]
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=100)
    type = models.CharField(max_length=4, choices=TYPES)
    biz_no = models.CharField(max_length=12, blank=True)  # 사업자등록번호 000-00-00000
    is_active = models.BooleanField(default=True, db_default=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(type__in=['BUY', 'SELL', 'BOTH']),
                                              name='ck_partner_type')]

    def __str__(self):
        return f'{self.code} {self.name}'


class ItemCategory(models.Model):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class Item(Stamped):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=100)
    category = models.ForeignKey(ItemCategory, on_delete=models.PROTECT, related_name='items')
    unit_code = models.CharField(max_length=10)  # 공통 코드 UNIT: EA, BOX ...
    is_active = models.BooleanField(default=True, db_default=True)
    # 2권 18장: 재고 종류. 어느 재고 계정(146·153·150)에 적을지 정한다. 거래가 생긴 뒤에는 DB 가 못 바꾸게 막는다.
    GOODS, MATERIAL, PRODUCT = 'GOODS', 'MATERIAL', 'PRODUCT'
    stock_type = models.CharField(max_length=8, default=GOODS, db_default=GOODS,
                                  choices=[(GOODS, '상품'), (MATERIAL, '원재료'), (PRODUCT, '제품')])

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(stock_type__in=['GOODS', 'MATERIAL', 'PRODUCT']),
                                              name='ck_item_stock_type')]

    def __str__(self):
        return f'{self.code} {self.name}'


class PartnerPrice(Stamped):
    """거래처별 단가. 같은 거래처·품목·구분에서 적용 기간이 겹치면 DB가 거부한다."""
    BUY, SELL = 'BUY', 'SELL'
    partner = models.ForeignKey(Partner, on_delete=models.PROTECT, related_name='prices')
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name='prices')
    kind = models.CharField(max_length=4, choices=[(BUY, '매입'), (SELL, '매출')])
    price = models.BigIntegerField()  # 원, 부가세 별도
    period = DateRangeField()  # [시작일, 종료일) 종료일 비우면 계속

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(price__gte=0), name='ck_price_nonneg'),
            ExclusionConstraint(
                name='ex_partner_price_period',
                expressions=[('partner', RangeOperators.EQUAL), ('item', RangeOperators.EQUAL),
                             ('kind', RangeOperators.EQUAL), ('period', RangeOperators.OVERLAPS)],
            ),
        ]


class Warehouse(models.Model):
    """창고. 2권 9장부터 여러 개(본사 창고·물류센터·매장)."""
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True, db_default=True)

    def __str__(self):
        return self.name


class WarehouseAccess(models.Model):
    """2권 9장: "내 창고". 한 줄이라도 있으면 그 사람은 여기 적힌 창고만 본다. 없으면 1권처럼 모든 창고."""
    user = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='warehouse_access')
    warehouse = models.ForeignKey(Warehouse, on_delete=models.CASCADE, related_name='+')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'warehouse'], name='uq_warehouse_access')]
