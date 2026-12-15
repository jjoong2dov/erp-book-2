import datetime as dt
from django.db import Error, transaction
from accounting import services as acc
from accounting.models import JournalLine
from accounts.models import User
from common.services import BusinessError
choi = User.objects.get(username='choi')
D = dt.date
acc.open_books(D(2027, 4, 1), 20_000_000, choi, capital=20_000_000)
e = acc.create_entry(D(2027, 4, 2), [('830', 30_000, 0, None, '복사지'),
                                     ('103', 0, 30_000, None, '')], choi)
print(e.doc_no, '소모품비', acc.balance('830'), '통장', acc.balance('103'))
try:
    acc.create_entry(D(2027, 4, 2), [('830', 30_000, 0, None, ''),
                                     ('103', 0, 29_000, None, '')], choi)
except BusinessError as err:
    print('거부:', err)

try:
    with transaction.atomic():
        JournalLine.objects.filter(entry=e, debit__gt=0).update(debit=50_000)
except Error as err:
    print('DB 가 거부:', str(err).splitlines()[0])

r = acc.reverse_entry(e.pk, D(2027, 4, 3), choi, '잘못 적음')
print(r.doc_no, '뒤집은 뒤 소모품비', acc.balance('830'), '통장', acc.balance('103'))
