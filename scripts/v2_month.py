"""2권 화면을 눌러 볼 연습 자료: 예제상사 2027년 3월 한 달.
새로 만든 빈 DB 에서만: migrate → seed_demo → python manage.py shell < scripts/v2_month.py
보험 요율·세액표 일부는 [연습용] 값이다. 실제 급여에 쓰지 않는다(실제 값 넣는 법은 부록 D)."""
import datetime as dt

from django.db import transaction
from django.utils import timezone

from accounting import services as acc
from accounts.models import User
from approval import services as ap
from finance import services as fs
from finance.models import TradeVoucher
from hr import attendance as at, leave as lv, services as hs
from hr.models import Employee, LeaveGrant
from inventory import assembly as asm, doc_services as ds
from masters.models import Item, Partner, Warehouse
from payroll import confirm as cf, deduct as dd, services as ps
from payroll.models import PayrollRun
from purchase import request_services as rs, services as pu
from sales import services as ss

kim, lee, han, park, choi, seo, ceo = (User.objects.get(username=u) for u in ('kim', 'lee', 'han', 'park', 'choi', 'seo', 'ceo'))
W1 = Warehouse.objects.get(code='W1')
pen, note, paper = (Item.objects.get(code=c) for c in ('P001', 'N001', 'A401'))
v1, v2, c1, c2 = (Partner.objects.get(code=c) for c in ('V001', 'V002', 'C001', 'C002'))
emp = {e.user.username: e for e in Employee.objects.select_related('user')}


def d(day, m=3):
    return dt.date(2027, m, day)


def t(day, h, mi=0):
    return timezone.make_aware(dt.datetime.combine(d(day), dt.time(h, mi)))


with transaction.atomic():
    assert not PayrollRun.objects.exists(), '빈 DB 에서만 돌립니다'
    # 장부 시작(3월 1일), 두 번째 창고
    acc.open_books(d(1), 20_000_000, choi, capital=20_000_000)
    w2 = Warehouse.objects.create(code='W2', name='제2 창고')

    # 구매 요청 → 결재 → 발주 → 입고 → 창고 이동
    r = rs.create_request(d(2), [(pen, 400, 500), (note, 200, 1200), (paper, 50, 4200)], park, need_by=d(10), memo='신학기 행사')
    doc = ap.submit_auto('PR', r.pk, park)
    ap.approve(doc.pk, ceo, '진행하세요')
    l = {x.item_id: x for x in r.lines.all()}
    po = rs.convert_to_order(r.pk, v1, [(l[pen.pk], 400, 500), (l[note.pk], 200, 1200)], kim, d(3))
    doc = ap.submit(po.pk, [lee], kim)
    ap.approve(doc.pk, lee)
    rc = pu.create_receipt(po.pk, W1, d(5), [(x, x.qty) for x in po.lines.all()], han)
    pu.confirm_receipt(rc.pk, han)
    ds.transfer(W1, w2, d(8), [(pen, 50)], han, '매장 진열')

    # 조립: 문구 세트 = 볼펜 3 + 노트 1
    gift = Item.objects.create(code='SET1', name='문구 세트', category=pen.category, unit_code='EA', stock_type='PRODUCT')
    asm.save_bom(gift, [(pen, 3), (note, 1)], han)
    asm.complete_assembly(asm.create_assembly(gift, 60, W1, d(9), han).pk, han)
    asm.create_assembly(gift, 100, W1, d(29), han)              # 자재가 모자라 완료할 수 없는 지시

    # 판매·수금(선입금 포함)
    so = ss.create_order(c1, d(10), [(gift, 40, 6000), (note, 50, 2200)], park)
    ss.confirm_order(so.pk, park)
    sh = ss.create_shipment(so.pk, W1, d(11), [(x, x.qty) for x in so.lines.all()], han)
    ss.confirm_shipment(sh.pk, han)
    p = fs.record_payment('IN', c1, d(20), 500_000, choi)
    fs.allocate(p.pk, TradeVoucher.objects.get(partner=c1).pk, 385_000, choi, day=d(20))

    # 지출 결의
    e = fs.create_expense(d(12), v2, '프린터 수리', 80_000, kim, account_code='820')
    doc = ap.submit_auto('EX', e.pk, kim)
    ap.approve(doc.pk, lee)
    fs.pay_expense(e.pk, d(15), choi)
    e = fs.create_expense(d(25), v2, '사무실 책상', 620_000, kim)
    ap.submit_auto('EX', e.pk, kim)                             # 결재 진행 중으로 남겨 둔다

    # 근태: 3월 1일은 공휴일. kim 은 18일 2시간 연장, 23일 휴가
    from hr.models import Holiday
    Holiday.objects.create(day=d(1), name='삼일절', kind='PUBLIC')
    o = at.request_overtime(emp['kim'], d(18), t(18, 18), t(18, 20), '행사 준비', kim)
    ap.approve(ap.submit_auto('OT', o.pk, kim).pk, lee)
    LeaveGrant.objects.create(employee=emp['kim'], kind='ANNUAL', grant_date=dt.date(2027, 1, 5), expire_date=dt.date(2028, 1, 5),
                              days=15, note='1년 근무')
    q = lv.request_leave(emp['kim'], d(23), d(23), 'DAY', '', kim)
    ap.approve(ap.submit_auto('LV', q.pk, kim).pk, lee)
    for un, x in emp.items():
        for day in hs.workdays(x, d(1), d(31)):
            if un == 'kim' and day.day == 23:
                continue
            at.punch(x, t(day.day, 9, 30 if (un, day.day) == ('park', 16) else 0), 'IN')      # park 은 16일 30분 지각
            at.punch(x, t(day.day, 20 if (un, day.day) == ('kim', 18) else 18), 'OUT')
        at.compute_month(x, '202703')
    fs.close_period('202703', choi, kind='ATTEND')

    # [연습용] 요율과 세액표, 고정 급여
    y, why, today = dt.date(2027, 1, 1), '[연습용] 실제 값이 아님', timezone.localdate()
    for k, v in [('HEALTH_RATE', '0.07'), ('LTC_RATE', '0.0091'), ('EMPINS_RATE', '0.018'), ('EMPINS_FIRM_RATE', '0.0025'),
                 ('NPS_MIN', '400000'), ('NPS_MAX', '6000000'), ('HEALTH_MIN', '20000'), ('HEALTH_MAX', '8000000'),
                 ('MEAL_LIMIT', '200000'), ('CHILD_TAX_1', '10000'), ('CHILD_TAX_2', '25000'), ('CHILD_TAX_MORE', '15000')]:
        ps.set_rule(k, v, y, why, today)
    dd.load_tax_table([(0, 2_000_000, [0, 0, 0]), (2_000_000, 3_000_000, [30_000, 20_000, 5_000]),
                       (3_000_000, 6_000_000, [100_000, 80_000, 40_000])], y, why)
    for un, base in [('lee', 3_800_000), ('kim', 2_717_000), ('park', 2_612_500), ('han', 2_508_000), ('choi', 3_135_000), ('seo', 2_821_500)]:
        ps.set_pay(emp[un], 'BASE', base, y)
        ps.set_pay(emp[un], 'MEAL', 200_000, y)
        dd.set_profile(emp[un], y, nps_base=base, health_base=base, family=1)
    run = ps.run_payroll('202703', d(10, 4), seo)
    cf.confirm_payroll(run.pk, seo)

print('연습 자료를 넣었습니다: 2027년 3월')
