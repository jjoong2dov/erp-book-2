"""2권 20장: 기초잔액 업로드부터 회계 마감·정정 급여까지 한 달을 이어서 돌린다.
기대 수치는 코드를 보지 않고 손으로 계산한 값이다(20장 본문의 표와 같다)."""
import datetime as dt

from django.test import TestCase
from django.utils import timezone

from accounting import reports as rp
from accounting import services as acc
from accounts.models import User
from approval import services as ap
from common import upload as up
from common.management.commands.daily_check import problems
from common.services import BusinessError
from finance import services as fs
from hr import attendance as at
from hr import leave as lv
from hr import services as hs
from hr.models import LeaveGrant, WorkSchedule
from inventory import assembly as asm
from inventory.models import StockBalance
from masters.models import Item
from payroll import confirm as cf
from payroll import services as pay
from purchase import request_services as rs
from purchase import services as ps
from sales import services as ss

from .factories import base
from .payroll_rates import test_profile, test_rates
from .test_v2_upload import xlsx


def day(d, m=4):
    return dt.date(2027, m, d)


class V2MonthTest(TestCase):
    def setUp(self):
        self.f = f = base()
        self.kim, self.lee = f['u1'], f['u2']
        self.boss = User.objects.create_superuser('cfo', password='pw-12345678')
        dept = self.kim.department
        dept.head = self.lee
        dept.save()
        self.box = Item.objects.create(code='M001', name='포장 상자', category=f['pen'].category, unit_code='EA',
                                       stock_type='MATERIAL')
        self.set = Item.objects.create(code='S001', name='필기 세트', category=f['pen'].category, unit_code='EA',
                                       stock_type='PRODUCT')
        for kind in ('PR', 'PO', 'EX', 'OT', 'LV'):
            ap.add_rule(kind, 0, None, '팀장 전결', [('TEAM_HEAD', None)])
        test_rates()
        sch = WorkSchedule.objects.create(code='NORMAL', name='통상 근무', start_time=dt.time(9),
                                          end_time=dt.time(18), break_minutes=60)
        self.e = hs.hire('E001', '김구매', dept, dt.date(2027, 1, 4), sch, self.boss, user=self.kim)
        pay.set_pay(self.e, 'BASE', 2_090_000, dt.date(2027, 1, 4))
        test_profile(self.e, dt.date(2027, 1, 4))

    def approve(self, kind, pk):
        ap.approve(ap.submit_auto(kind, pk, self.kim).pk, self.lee)

    def acct(self, *codes):
        return tuple(acc.balance(c) for c in codes)

    def test_one_month(self):
        f, kim = self.f, self.kim
        pen, wh = f['pen'], f['wh']

        # 1. 기초잔액 업로드 → 회계 전환(4/1, 통장 500만 원)
        b = up.start_upload('기초.xlsx', xlsx([
            ('재고', 'P001', 'W1', 100, 450, None), ('재고', 'N001', 'W1', 20, 1200, None),
            ('재고', 'M001', 'W1', 50, 100, None), ('미수금', 'C001', None, None, None, 50000)]), day(31, 3), self.boss)
        up.confirm_upload(b.pk, self.boss)
        acc.open_books(day(1), 5_000_000, self.boss)
        self.assertEqual(self.acct('146', '153', '108', '375'), (69_000, 5_000, 50_000, -5_124_000))

        # 2. 구매 요청 → 결재 → 발주 → 결재 → 입고(볼펜 100 @500)
        r = rs.create_request(day(2), [(pen, 100, 500)], kim)
        self.approve('PR', r.pk)
        po = rs.convert_to_order(r.pk, f['buyer'], [(r.lines.get(), 100, 500)], kim, day(2))
        self.approve('PO', po.pk)
        rc = ps.create_receipt(po.pk, wh, day(5), [(po.lines.get(), 100)], kim)
        ps.confirm_receipt(rc.pk, kim)
        self.assertEqual(StockBalance.objects.get(item=pen).amount, 95_000)       # 200개, 평균 475

        # 3. 조립: 세트 10개 = 볼펜 20(9,500) + 노트 10(12,000) + 상자 10(1,000)
        asm.save_bom(self.set, [(pen, 2), (f['note'], 1), (self.box, 1)], kim)
        o = asm.complete_assembly(asm.create_assembly(self.set, 10, wh, day(8), kim).pk, kim)
        self.assertEqual(o.amount, 22_500)

        # 4. 판매: 세트 8 @5,000 + 볼펜 30 @900 → 67,000 + 부가세 6,700. 출고 뒤 100,000원을 받음
        so = ss.create_order(f['seller'], day(9), [(self.set, 8, 5000), (pen, 30, 900)], kim)
        ss.confirm_order(so.pk, kim)
        s = ss.create_shipment(so.pk, wh, day(12), [(l, l.qty) for l in so.lines.all()], kim)
        ss.confirm_shipment(s.pk, kim)
        self.assertEqual(self.acct('455', '451'), (18_000, 14_250))
        fs.record_payment('IN', f['seller'], day(20), 100_000, kim)
        fs.record_payment('OUT', f['buyer'], day(25), 55_000, kim)
        self.assertEqual(fs.partner_balance(f['seller'])['receivable'], 23_700)
        self.assertEqual(fs.partner_balance(f['buyer'])['payable'], 0)

        # 5. 지출 결의: 복합기 수리 88,000
        ex = fs.create_expense(day(26), f['buyer'], '복합기 수리', 88_000, kim, account_code='820')
        self.approve('EX', ex.pk)
        fs.pay_expense(ex.pk, day(27), self.lee)

        # 6. 근태: 4/6 두 시간 연장(승인), 4/7 연차 → 급여
        def t(d, h):
            return timezone.make_aware(dt.datetime.combine(d, dt.time(h)))
        ot = at.request_overtime(self.e, day(6), t(day(6), 18), t(day(6), 20), '입고 몰림', kim)
        self.approve('OT', ot.pk)
        LeaveGrant.objects.create(employee=self.e, kind='MONTHLY', grant_date=day(4, 2), expire_date=dt.date(2028, 1, 4), days=2)
        leave = lv.request_leave(self.e, day(7), day(7), 'DAY', '', kim)
        self.approve('LV', leave.pk)
        for d in hs.workdays(self.e, day(1), day(30)):
            if d != day(7):
                at.punch(self.e, t(d, 9), 'IN')
                at.punch(self.e, t(d, 20 if d == day(6) else 18), 'OUT')
        at.compute_month(self.e, '202704')
        fs.close_period('202704', self.boss, kind='ATTEND')
        run = cf.confirm_payroll(pay.run_payroll('202704', day(10, 5), self.boss).pk, self.boss)
        self.assertEqual(pay.gross(run, self.e), 2_120_000)                       # 기본급 + 연장 30,000
        self.assertEqual(pay.total(run, self.e, 'DEDUCT'), 239_230)
        self.assertEqual(pay.total(run, self.e, 'FIRM'), 211_530)
        self.assertEqual(pay.net(run, self.e), 1_880_770)

        # 7. 마감: 업무 → 급여 → 회계. 재무제표
        for k in ('TRADE', 'PAYROLL', 'BOOKS'):
            fs.close_period('202704', self.boss, kind=k)
        pl = rp.income_statement(day(1), day(30))
        self.assertEqual((pl['revenue'], pl['expense'], pl['net']), (67_000, 2_451_780, -2_384_780))
        bs = rp.balance_sheet(day(30))
        self.assertEqual((bs['total_assets'], bs['total_liab_equity']), (5_077_450, 5_077_450))
        self.assertEqual(self.acct('103', '146', '153', '150'), (4_957_000, 83_250, 4_000, 4_500))
        self.assertEqual(self.acct('254', '253'), (-239_230, -2_092_300))

        # 8. 마감 뒤: 4월 거래는 막히고, 급여 지급과 소급 인상은 5월 전표로
        with self.assertRaisesMessage(BusinessError, '마감된 기간'):
            fs.record_payment('IN', f['seller'], day(30), 1000, kim)
        cf.record_payouts(run.pk, day(10, 5), {self.e: 1_880_770}, self.boss)
        self.assertEqual(cf.payout_diff(run), [])
        pay.set_pay(self.e, 'BASE', 2_299_000, day(1))                            # 4월부터 시급 11,000원이 되게
        c = cf.confirm_payroll(cf.make_correction(run.pk, day(25, 5), '소급 인상', self.boss).pk, self.boss)
        got = {l.item.code: l.amount for l in c.lines.all()}
        self.assertEqual((got['BASE'], got['OT_PAY']), (209_000, 3_000))          # 연장 수당도 오른다
        after = rp.income_statement(day(1), day(30))
        self.assertEqual(after['net'], -2_384_780)                                # 마감한 4월 숫자는 그대로
        self.assertEqual(acc.balance('801'), 2_120_000 + 212_000)

        # 9. 매일 점검도 이상 없음
        self.assertEqual(problems(), [])

    def test_rejected_and_recalled_leave_nothing(self):
        """결재가 반려·회수된 문서는 재고도 장부도 건드리지 않는다."""
        f, kim = self.f, self.kim
        acc.open_books(day(1), 1_000_000, self.boss)
        po = ps.create_order(f['buyer'], day(2), [(f['pen'], 10, 500)], kim)
        ap.reject(ap.submit_auto('PO', po.pk, kim).pk, self.lee, '단가 확인')
        with self.assertRaises(BusinessError):
            rc = ps.create_receipt(po.pk, f['wh'], day(3), [(po.lines.get(), 10)], kim)
            ps.confirm_receipt(rc.pk, kim)
        ex = fs.create_expense(day(3), f['buyer'], '간식', 10_000, kim)
        ap.recall(ap.submit_auto('EX', ex.pk, kim).pk, kim)
        with self.assertRaises(BusinessError):
            fs.pay_expense(ex.pk, day(3), self.lee)
        self.assertEqual(acc.balance('103'), 1_000_000)
        self.assertEqual(problems(), [])
