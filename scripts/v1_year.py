"""1권 구조 DB 에 '예제상사 1~11월' 거래를 넣는다(2권 1장).
1권 함수만 쓰므로 1권 완성본(v2-start)에서도, 2권 코드에서도 돌아간다.
seed_demo 다음에: python manage.py shell < scripts/v1_year.py
같은 순서·같은 값이라 몇 번을 새 DB 에서 돌려도 결과가 같다(난수 씨앗 고정)."""
import datetime as dt
import random

from django.db import transaction

from accounts.models import User
from approval import services as ap
from finance import services as fs
from finance.models import PartnerOpeningBalance, TradeVoucher
from inventory import doc_services as ds
from inventory.models import StockOpening
from inventory.services import post_openings
from masters.models import Item, Partner, Warehouse
from purchase import services as ps
from sales import services as ss

R = random.Random(2027)
YEAR = 2027
kim, lee, han, park, choi = (User.objects.get(username=u) for u in ('kim', 'lee', 'han', 'park', 'choi'))
wh = Warehouse.objects.get(code='W1')
items = list(Item.objects.order_by('code'))
cost = {'A401': 4200, 'N001': 1200, 'P001': 500, 'P002': 500, 'S001': 6500}
price = {k: v * 18 // 10 // 10 * 10 for k, v in cost.items()}       # 원가의 1.8배, 10원 단위
vendors = list(Partner.objects.filter(type__in=['BUY', 'BOTH']).order_by('code'))
customers = list(Partner.objects.filter(type__in=['SELL', 'BOTH']).order_by('code'))


def d(m, day):
    return dt.date(YEAR, m, day)


with transaction.atomic():
    for it in items:
        StockOpening.objects.create(item=it, warehouse=wh, qty=200, unit_cost=cost[it.code],
                                    created_by=choi, updated_by=choi)
    post_openings(choi)
    PartnerOpeningBalance.objects.create(partner=customers[0], kind='RECV', amount=300000, as_of=d(1, 1),
                                         created_by=choi, updated_by=choi)
    PartnerOpeningBalance.objects.create(partner=vendors[0], kind='PAY', amount=200000, as_of=d(1, 1),
                                         created_by=choi, updated_by=choi)

for m in range(1, 12):
    # 구매: 달마다 2건, 결재 → 입고 두 번(일부만 먼저)
    for k in range(2):
        v = vendors[(m + k) % len(vendors)]
        picks = R.sample(items, 3)
        lines = [(it, R.choice([50, 100, 150]), cost[it.code] + R.choice([-50, 0, 0, 50])) for it in picks]
        po = ps.create_order(v, d(m, 2 + k), lines, kim)
        doc = ap.submit(po.pk, [lee], kim)
        ap.approve(doc.pk, lee)
        pl = list(po.lines.order_by('line_no'))
        r1 = ps.create_receipt(po.pk, wh, d(m, 5 + k), [(l, l.qty // 2) for l in pl], han)
        ps.confirm_receipt(r1.pk, han)
        r2 = ps.create_receipt(po.pk, wh, d(m, 9 + k), [(l, l.qty - l.qty // 2) for l in pl], han)
        ps.confirm_receipt(r2.pk, han)
        if m % 4 == 0 and k == 0:     # 넉 달에 한 번 구매 반품
            rl = r1.lines.order_by('id').first()
            pr = ds.create_purchase_return(v, wh, d(m, 12), [(rl, 5)], '불량', han)
            ds.confirm_return(pr.pk, han)
    # 판매: 달마다 3건, 확정 → 출고
    for k in range(3):
        c = customers[(m + k) % len(customers)]
        picks = R.sample(items, 2)
        so = ss.create_order(c, d(m, 13 + k), [(it, R.choice([20, 40, 60]), price[it.code]) for it in picks], park)
        ss.confirm_order(so.pk, park)
        sh = ss.create_shipment(so.pk, wh, d(m, 16 + k), [(l, l.qty) for l in so.lines.order_by('line_no')], han)
        ss.confirm_shipment(sh.pk, han)
        if m % 3 == 0 and k == 1:     # 석 달에 한 번 판매 반품
            sr = ds.create_sales_return(c, wh, d(m, 20), [(sh.lines.order_by('id').first(), 3)], '단순 변심', han)
            ds.confirm_return(sr.pk, han)
    # 돈: 그달 전표를 거래처별로 모아 수금·지급(넷 중 하나쯤은 결제하지 않고 남김)
    for kind, pay_kind in (('SALES', 'IN'), ('PURCHASE', 'OUT')):
        vs = TradeVoucher.objects.filter(kind=kind, voucher_date__month=m, total__gt=0).order_by('id')
        for v in vs:
            if R.random() < 0.25:
                continue
            p = fs.record_payment(pay_kind, v.partner, d(m, 25), v.total, choi)
            fs.allocate(p.pk, v.pk, v.total, choi)
    if m <= 10:
        fs.close_period(f'{YEAR}{m:02d}', choi)

print('v1_year 끝:', TradeVoucher.objects.count(), '전표')
