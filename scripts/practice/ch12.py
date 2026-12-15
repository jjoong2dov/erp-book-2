import datetime as dt
from accounting import services as acc
from accounting.models import JournalEntry
from accounts.models import User
from approval import services as ap
from finance import services as fs
from masters.models import Item, Partner, Warehouse
from purchase import services as ps
from sales import services as ss
u = {x.username: x for x in User.objects.all()}
D, w1, pen = dt.date, Warehouse.objects.get(code='W1'), Item.objects.get(code='P001')
v1, c1 = Partner.objects.get(code='V001'), Partner.objects.get(code='C001')
acc.open_books(D(2027, 4, 1), 5_000_000, u['choi'], capital=5_000_000)
po = ps.create_order(v1, D(2027, 4, 2), [(pen, 100, 500)], u['kim'])
ap.approve(ap.submit_auto('PO', po.pk, u['kim']).pk, u['lee'])
rc = ps.create_receipt(po.pk, w1, D(2027, 4, 5), [(po.lines.get(), 100)], u['han'])
ps.confirm_receipt(rc.pk, u['han'])
so = ss.create_order(c1, D(2027, 4, 6), [(pen, 40, 900)], u['park'])
ss.confirm_order(so.pk, u['park'])
sh = ss.create_shipment(so.pk, w1, D(2027, 4, 7), [(so.lines.get(), 40)], u['han'])
ss.confirm_shipment(sh.pk, u['han'])
fs.record_payment('IN', c1, D(2027, 4, 9), 39_600, u['choi'])
for e in JournalEntry.objects.exclude(source_type='OPENING').order_by('pk'):
    print(e.doc_no, e.memo)
    for l in e.lines.select_related('account').order_by('pk'):
        print('   ', l.account.code, f'{l.account.name:8} 차 {l.debit:>7,} 대 {l.credit:>7,}')
