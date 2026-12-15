import datetime as dt
from decimal import Decimal
from django.db import transaction
from accounts.models import User
from common.services import BusinessError
from inventory import doc_services as ds
from inventory.models import StockBalance, StockOpening
from inventory.services import post_openings, reconcile
from masters.models import Item, Warehouse
han = User.objects.get(username='han')
pen, w1 = Item.objects.get(code='P001'), Warehouse.objects.get(code='W1')
w2 = Warehouse.objects.create(code='W2', name='제2 창고')
StockOpening.objects.create(item=pen, warehouse=w1, qty=100, unit_cost=Decimal('450'),
                            created_by=han, updated_by=han)
with transaction.atomic():
    post_openings(han)

ds.transfer(w1, w2, dt.date(2027, 3, 8), [(pen, 30)], han, '매장 진열')
for b in StockBalance.objects.filter(item=pen).order_by('warehouse__code'):
    print(b.warehouse.name, b.qty, '개', b.amount, '원')

try:
    ds.transfer(w1, w2, dt.date(2027, 3, 8), [(pen, 80)], han)
except BusinessError as e:
    print('거부:', e)

print('대사 차이:', reconcile())
