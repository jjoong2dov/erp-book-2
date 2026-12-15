import datetime as dt
from django.db import transaction
from accounts.models import User
from common.services import BusinessError
from finance import services as fs
from finance.models import PaymentAllocation
from masters.models import Partner
choi, c1 = User.objects.get(username='choi'), Partner.objects.get(code='C001')
D = dt.date
p = fs.record_payment('IN', c1, D(2027, 3, 2), 500_000, choi)
print('미리 받음:', fs.partner_balance(c1))
with transaction.atomic():
    v = fs.make_voucher('SALES', c1, D(2027, 3, 10), 'SHIPMENT', 1, 350_000, choi)

fs.allocate(p.pk, v.pk, 385_000, choi, day=D(2027, 3, 10))
a = PaymentAllocation.objects.get(payment=p, voucher=v)       # 맞춘 기록 한 줄
print('맞춘 뒤:', fs.partner_balance(c1))
try:
    fs.refund(p.pk, 200_000, D(2027, 3, 12), choi)
except BusinessError as e:
    print('거부:', e)

fs.unallocate(a.pk, D(2027, 3, 15), choi)
fs.refund(p.pk, 200_000, D(2027, 3, 15), choi)
print('취소하고 20만 원 돌려준 뒤:', fs.partner_balance(c1))
