import datetime as dt
from decimal import Decimal
from django.db import transaction
from accounting import services as acc
from accounts.models import User
from common.services import BusinessError
from inventory import assembly as asm
from inventory.models import StockBalance, StockOpening
from inventory.services import post_openings, reconcile
from masters.models import Item, ItemCategory, Warehouse
D, w1 = dt.date, Warehouse.objects.get(code='W1')
han, choi = User.objects.get(username='han'), User.objects.get(username='choi')
cat = ItemCategory.objects.get(code='PEN')
pen, note = Item.objects.get(code='P001'), Item.objects.get(code='N001')
box = Item.objects.create(code='M001', name='포장 상자', category=cat,
                          unit_code='EA', stock_type='MATERIAL')
gift = Item.objects.create(code='SET1', name='필기 세트', category=cat,
                           unit_code='EA', stock_type='PRODUCT')
with transaction.atomic():
    for item, qty, cost in ((pen, 100, '333.3333'), (note, 40, '1200'),
                            (box, 30, '150')):
        _ = StockOpening.objects.create(item=item, warehouse=w1, qty=qty,
                                        unit_cost=Decimal(cost), created_by=han, updated_by=han)
    post_openings(han)

acc.open_books(D(2027, 4, 1), 0, choi)
def show(label):
    rows = StockBalance.objects.select_related('item').order_by('item__code')
    print(label, {b.item.name: (b.qty, b.amount) for b in rows})
    print('    146 상품', acc.balance('146'), ' 153 원재료', acc.balance('153'),
          ' 150 제품', acc.balance('150'))

show('조립 전')
bom = asm.save_bom(gift, [(pen, 2), (note, 1), (box, 1)], han)
o = asm.create_assembly(gift, 10, w1, D(2027, 4, 5), han)
asm.complete_assembly(o.pk, han)
show('조립 뒤')
try:
    asm.complete_assembly(asm.create_assembly(gift, 45, w1, D(2027, 4, 5), han).pk, han)
except BusinessError as e:
    print('거부:', e)

print('재고 대사 차이', reconcile())
