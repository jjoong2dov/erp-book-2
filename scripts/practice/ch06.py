import datetime as dt
from accounts.models import User
from approval import services as ap
from masters.models import Item, Partner
from purchase import services as ps
u = {x.username: x for x in User.objects.all()}
v1, pen = Partner.objects.get(code='V001'), Item.objects.get(code='P001')
po = ps.create_order(v1, dt.date(2027, 3, 2), [(pen, 100, 500)], u['kim'])
doc = ap.submit_doc('PO', po.pk, [u['lee'], u['ceo']], u['kim'], '신학기 물량')
po.refresh_from_db(); print('올린 뒤:', po.status)
ap.approve(doc.pk, u['lee'])
po.refresh_from_db(); print('팀장 승인 뒤:', po.status)
ap.approve(doc.pk, u['ceo'])
po.refresh_from_db(); print('대표 승인 뒤:', po.status)
