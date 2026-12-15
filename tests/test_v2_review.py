"""2권 20장: 여러 장에 걸친 빈틈. 다 만든 뒤 처음부터 다시 읽으며 찾은 것들을 시험으로 못 박아 둔다."""
import datetime as dt

from django.contrib.auth.models import Permission
from django.db import IntegrityError, transaction
from django.db.backends.postgresql.psycopg_any import DateRange
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounting import reports as rp
from accounting import services as acc
from accounting.models import JournalEntry
from accounts.models import DataScope, Department, User
from accounts.services import retire
from approval import services as ap
from approval.models import ApprovalDoc, Delegation
from common import upload as up
from common.services import BusinessError
from finance import services as fs
from finance.models import PaymentAllocation, PeriodClose, TradeVoucher
from hr import attendance as at
from hr import leave as lv
from hr import services as hs
from hr.models import DailyAttendance, Holiday, LeaveGrant
from inventory import doc_services as ds
from inventory.models import Bom, BomLine, StockCount, StockLedger, StockOpening
from inventory.services import post_openings
from masters.models import WarehouseAccess
from payroll import confirm as cf
from payroll import deduct as dd
from payroll import services as ps
from payroll.models import Payslip, TaxBracket
from purchase import services as pur

from .factories import D, base
from .test_flow import FlowTest
from .test_v2_approval_line import ApprovalRuleTest
from .test_v2_leave import HIRE, LeaveTest
from .test_v2_payroll_confirm import PAY, PayrollConfirmTest
from .test_v2_upload import GOOD, xlsx
from .test_v2_warehouse import two_wh


def only_setup(cls):
    """준비(setUp 과 도우미)만 물려받고 그 파일의 시험은 다시 돌리지 않는다."""
    return type(cls.__name__ + 'Base', (cls,), {n: None for n in dir(cls) if n.startswith('test_')})


class ApprovalGapTest(only_setup(ApprovalRuleTest)):
    def give(self, owner, delegate):
        today = timezone.localdate()
        Delegation.objects.create(owner=self.u[owner], delegate=self.u[delegate], period=DateRange(today, today + dt.timedelta(5)))

    def test_one_person_cannot_finish_two_steps(self):
        self.give('lee', 'oh')                                             # 팀장이 본부장에게 맡겼다
        doc = ap.submit_auto('PO', self.po(1000).pk, self.u['kim'])        # 결재선: lee → oh
        with self.assertRaisesMessage(BusinessError, '다른 단계'):
            ap.approve(doc.pk, self.u['oh'])
        self.assertEqual(ap.inbox(self.u['oh']), [])

    def test_rule_cannot_be_bypassed_by_service(self):
        po = self.po(100)
        for call in (lambda: ap.submit(po.pk, [self.u['jung']], self.u['kim']),
                     lambda: ap.submit_doc('PO', po.pk, [self.u['jung']], self.u['kim'])):
            with self.assertRaisesMessage(BusinessError, '직접 고를 수 없습니다'):
                call()

    def test_delegation_ends_with_retirement(self):
        self.give('lee', 'jung')
        doc = ap.submit_auto('PO', self.po(100).pk, self.u['kim'])
        retire(self.u['lee'], timezone.localdate(), self.u['ceo'])
        self.assertEqual(ap.inbox(self.u['jung']), [])
        with self.assertRaisesMessage(BusinessError, '차례가 아닙니다'):
            ap.approve(doc.pk, self.u['jung'])

    def test_done_list_and_delegate_sees_only_the_current_step(self):
        self.give('oh', 'jung')
        doc = ap.submit_auto('PO', self.po(1000).pk, self.u['kim'])
        url = reverse('approval_detail', args=[doc.pk])
        self.client.force_login(self.u['jung'])
        self.assertEqual(self.client.get(url).status_code, 404)            # 아직 본부장 차례가 아니다
        ap.approve(doc.pk, self.u['lee'])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_login(self.u['lee'])
        self.assertIn(doc, self.client.get(reverse('approval_inbox')).context['done'])   # 뒷사람이 대기 중이어도 보인다

    def test_drafter_heading_two_levels(self):
        top = Department.objects.create(code='HQ', name='본사', head=self.u['ceo'])
        Department.objects.filter(code='M00').update(parent=top, head=self.u['lee'])     # 이팀장이 본부장도 겸한다
        doc = ap.submit_auto('PO', self.po(1000, by='lee').pk, self.u['lee'])
        self.assertEqual(self.approvers(doc), ['ceo'])

    def test_long_comment(self):
        with self.assertRaisesMessage(BusinessError, '의견이 너무 깁니다'):
            ap.submit_auto('PO', self.po(100).pk, self.u['kim'], comment='가' * 200)


class LeaveGapTest(only_setup(LeaveTest)):
    def grant(self, days=5):
        return LeaveGrant.objects.create(employee=self.e, kind='ANNUAL', grant_date=HIRE, expire_date=dt.date(2028, 1, 4), days=days, note='시험')

    def test_one_open_approval_per_leave_in_db(self):
        self.grant()
        r = lv.request_leave(self.e, dt.date(2027, 3, 8), dt.date(2027, 3, 8), 'DAY', '', self.u)
        doc = ap.submit_doc('LV', r.pk, [self.lead], self.u)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ApprovalDoc.objects.create(kind='LV', leave=r, title='또', drafter=self.u)
        self.assertEqual(doc.leave, r)

    def test_holiday_after_request(self):
        self.grant()
        r = lv.request_leave(self.e, dt.date(2027, 3, 8), dt.date(2027, 3, 9), 'DAY', '', self.u)
        doc = ap.submit_doc('LV', r.pk, [self.lead], self.u)
        Holiday.objects.create(day=dt.date(2027, 3, 9), name='회사 휴일', kind='COMPANY')
        with self.assertRaisesMessage(BusinessError, '일수가 달라졌습니다'):
            ap.approve(doc.pk, self.lead)
        ap.reject(doc.pk, self.lead, '다시 올려 주세요')
        lv.submit_leave(r.pk, self.u)
        r.refresh_from_db()
        self.assertEqual(r.days, 1)

    def test_month_end_hire(self):
        """1월 31일 입사: 첫 달은 2월 28일까지고 3월 1일에 생긴다(민법 제160조 제3항)."""
        self.assertEqual(lv.add_months(dt.date(2027, 1, 31), 1), dt.date(2027, 3, 1))
        self.assertEqual(lv.add_months(dt.date(2027, 1, 31), 2), dt.date(2027, 3, 31))
        self.assertEqual(lv.add_years(dt.date(2028, 2, 29), 1), dt.date(2029, 3, 1))
        self.assertEqual(lv.add_years(dt.date(2028, 2, 29), 4), dt.date(2032, 2, 29))

    def test_grant_gone_stale_after_attendance_fix(self):
        self.attend(HIRE, dt.date(2027, 2, 3))
        g = lv.grant_until(self.e, dt.date(2027, 2, 4))[0]
        self.assertEqual(lv.stale_grants(self.e), [])
        DailyAttendance.objects.filter(work_date=dt.date(2027, 1, 20)).update(regular=0, short=480)
        self.assertEqual([x for x, _ in lv.stale_grants(self.e)], [g])
        lv.judge_grant(self.e, 'MONTHLY', g.grant_date, 0, '1월 20일 결근이 나중에 확인됨', self.admin)
        g.refresh_from_db()
        self.assertEqual((g.days, lv.stale_grants(self.e)), (0, []))
        with self.assertRaisesMessage(BusinessError, '이미 있습니다'):
            lv.judge_grant(self.e, 'MONTHLY', g.grant_date, 1, '또', self.admin)

    def test_closed_attendance_blocks_absence_and_retirement(self):
        self.attend(dt.date(2027, 3, 1), dt.date(2027, 3, 31))
        fs.close_period('202703', self.admin, kind='ATTEND')
        with self.assertRaisesMessage(BusinessError, '마감된 기간'):
            hs.add_absence(self.e, dt.date(2027, 3, 10), dt.date(2027, 3, 10), '병가', self.admin)
        with self.assertRaisesMessage(BusinessError, '마감된 기간'):
            hs.retire_employee(self.e, dt.date(2027, 3, 15), self.admin)
        hs.retire_employee(self.e, dt.date(2027, 3, 31), self.admin)         # 마감한 달의 마지막 날 퇴사는 근태가 바뀌지 않는다

    def test_late_out_punch_for_closed_month(self):
        self.attend(dt.date(2027, 3, 1), dt.date(2027, 3, 31))
        last = lambda d, h: timezone.make_aware(dt.datetime.combine(d, dt.time(h)))
        at.punch(self.e, last(dt.date(2027, 3, 31), 9), 'IN')
        fs.close_period('202703', self.admin, kind='ATTEND')
        with self.assertRaisesMessage(BusinessError, '2027-03'), transaction.atomic():
            at.punch(self.e, last(dt.date(2027, 4, 1), 2), 'OUT', by=self.admin, reason='퇴근 누락')


class FinanceGapTest(TestCase):
    def setUp(self):
        self.f = base()

    def voucher(self, day, total=11_000):
        return fs.make_voucher('SALES', self.f['seller'], day, 'SHIPMENT', 1, total * 10 // 11, self.f['u1'])

    def test_months_close_in_order(self):
        fs.close_period('202703', self.f['u1'])
        with self.assertRaisesMessage(BusinessError, '2027-04 마감이 먼저'):
            fs.close_period('202705', self.f['u1'])
        fs.close_period('202704', self.f['u1'])
        for m in range(5, 13):
            fs.close_period(f'2027{m:02d}', self.f['u1'])
        fs.close_period('202801', self.f['u1'])
        self.assertEqual(PeriodClose.objects.count(), 11)

    def test_dates_follow_the_money(self):
        u, day = self.f['u1'], lambda d: dt.date(2027, 4, d)
        p = fs.record_payment('IN', self.f['seller'], day(10), 11_000, u)
        v = self.voucher(day(12))
        with self.assertRaisesMessage(BusinessError, '맞춘 날은'):
            fs.allocate(p.pk, v.pk, 1_000, u, day=day(11))
        fs.allocate(p.pk, v.pk, 1_000, u)                                  # 비우면 둘 중 늦은 날
        a = PaymentAllocation.objects.get()
        self.assertEqual(a.alloc_date, day(12))
        with self.assertRaisesMessage(BusinessError, '취소일은'):
            fs.unallocate(a.pk, day(11), u)
        with self.assertRaisesMessage(BusinessError, '환급일은'):
            fs.refund(p.pk, 100, day(9), u)

    def test_partner_needed_on_credit_accounts(self):
        with self.assertRaisesMessage(BusinessError, '거래처가 있어야'):
            acc.create_entry(D, [('108', 100, 0, None, ''), ('103', 0, 100, None, '')], self.f['u1'])

    def test_practice_entries_of_two_partners(self):
        f = self.f
        f['seller2'] = type(f['seller']).objects.create(code='C999', name='둘째 고객', type='SELL')
        acc.create_entry(D, [('108', 100, 0, f['seller'], ''), ('108', 0, 100, f['seller2'], '')], f['u1'])
        with self.assertRaisesMessage(BusinessError, '남아 있습니다'):         # 계정 합계는 0이지만 거래처 잔액이 남는다
            acc.open_books(dt.date(2027, 5, 1), 1_000, f['u1'])

    def test_openings_closed_after_books_open(self):
        acc.open_books(dt.date(2027, 4, 1), 1_000, self.f['u1'])
        StockOpening.objects.create(item=self.f['pen'], warehouse=self.f['wh'], qty=1, unit_cost=100,
                                    created_by=self.f['u1'], updated_by=self.f['u1'])
        with self.assertRaisesMessage(BusinessError, '회계를 시작한 뒤'), transaction.atomic():
            post_openings(self.f['u1'])
        self.client.force_login(User.objects.create_superuser('root', password='pw-12345678'))
        self.assertEqual(self.client.get('/admin/finance/partneropeningbalance/add/').status_code, 403)

    def test_balance_sheet_in_one_query(self):
        acc.open_books(dt.date(2027, 4, 1), 5_000, self.f['u1'], capital=3_000)
        with self.assertNumQueries(1):
            b = rp.balance_sheet(dt.date(2027, 4, 30))
        self.assertEqual((b['total_assets'], b['total_liab_equity']), (5_000, 5_000))

    def test_payment_list_finds_unallocated(self):
        u = User.objects.create_superuser('root', password='pw-12345678')
        p = fs.record_payment('IN', self.f['seller'], D, 11_000, u)
        self.client.force_login(u)
        url = reverse('payment_list') + '?left=1'
        self.assertContains(self.client.get(url), p.doc_no)
        fs.allocate(p.pk, self.voucher(D).pk, 11_000, u)
        self.assertNotContains(self.client.get(url), p.doc_no)

    def test_cancel_order_on_screen(self):
        self.client.force_login(User.objects.create_superuser('root', password='pw-12345678'))
        po = pur.create_order(self.f['buyer'], D, [(self.f['pen'], 10, 500)], self.f['u1'])
        self.client.post(reverse('po_cancel', args=[po.pk]))
        po.refresh_from_db()
        self.assertEqual(po.status, 'CANCELED')


class ReturnVatTest(only_setup(FlowTest)):
    def returned_vat(self, s, n):
        line = s.lines.get()
        line.refresh_from_db()
        d = ds.create_sales_return(self.f['seller'], self.f['wh'], D, [(line, n)], '파손', self.f['u1'])
        ds.confirm_return(d.pk, self.f['u1'])
        return -TradeVoucher.objects.get(source_type='RETURN', source_id=d.pk).vat

    def out(self, qty, price):
        from sales import services as ss
        self.buy(10, 100)
        s = self.sell(qty, price)
        ss.confirm_shipment(s.pk, self.f['u1'])
        return s

    def test_split_return_gives_back_every_won(self):
        s = self.out(2, 505)                                               # 세액 101원. 매번 버리면 50 + 50 = 100원
        self.assertEqual([self.returned_vat(s, 1), self.returned_vat(s, 1)], [50, 51])

    def test_return_made_by_book1_code(self):
        s = self.out(3, 509)                                               # 세액 152원
        back = self.returned_vat(s, 1) + self.returned_vat(s, 1)
        # 1권 코드였다면 두 번 모두 509원의 10%를 버려 50원씩만 돌려줬다
        for v in TradeVoucher.objects.filter(source_type='RETURN'):
            v.vat, v.total = -50, -559
            v.save()
        self.assertEqual((back, self.returned_vat(s, 1)), (101, 52))       # 100 + 52 = 152


class StockGapTest(TestCase):
    def setUp(self):
        self.f = two_wh()

    def test_ledger_shows_only_my_warehouse(self):
        f = self.f
        t = ds.transfer(f['wh2'], f['wh'], D, [(f['pen'], 1)], f['u1'])
        u = f['u1']
        u.user_permissions.add(*Permission.objects.filter(codename__in=['view_stockledger', 'view_stockbalance']))
        DataScope.objects.create(user=u, scope='DEPT')
        WarehouseAccess.objects.create(user=u, warehouse=f['wh2'])
        self.client.force_login(u)
        rows = self.client.get(reverse('ledger', args=[f['pen'].pk])).context['rows']
        self.assertEqual({r.warehouse_id for r in rows}, {f['wh2'].pk})
        self.assertEqual(rows[-1].ref, t.doc_no)
        self.assertEqual({r['warehouse__name'] for r in self.client.get(reverse('movement')).context['rows']}, {'물류센터'})

    def test_bom_item_type_message(self):
        f = self.f
        part = f['note']
        b = Bom.objects.create(product=type(part).objects.create(code='G9', name='세트', category=part.category, unit_code='EA', stock_type='PRODUCT'),
                               version=1, created_by=f['u1'], updated_by=f['u1'])
        BomLine.objects.create(bom=b, component=part, qty=1)
        self.client.force_login(User.objects.create_superuser('root', password='pw-12345678'))
        r = self.client.post(reverse('item_edit', args=[part.pk]), dict(code=part.code, name=part.name, category=part.category_id,
                                                                       unit_code='EA', stock_type='PRODUCT', is_active='on'))
        self.assertContains(r, '자재 명세서가 있는 품목')

    def test_cancel_count_screen(self):
        c = ds.open_count(self.f['wh'], D, self.f['u1'])
        self.client.force_login(User.objects.create_superuser('root', password='pw-12345678'))
        self.client.post(reverse('count_detail', args=[c.pk]), {'cancel': '1'})
        self.assertEqual(StockCount.objects.get().status, 'CANCELED')
        ds.transfer(self.f['wh'], self.f['wh2'], D, [(self.f['pen'], 1)], self.f['u1'])


class UploadGapTest(TestCase):
    def setUp(self):
        self.f = base()
        self.u = self.f['u1']

    def start(self, rows):
        return up.start_upload('기초.xlsx', xlsx(rows), D, self.u)

    def test_other_peoples_openings_stay(self):
        StockOpening.objects.create(item=self.f['note'], warehouse=self.f['wh'], qty=7, unit_cost=100, created_by=self.u, updated_by=self.u)
        up.confirm_upload(self.start([GOOD[0]]).pk, self.u)
        self.assertEqual(list(StockLedger.objects.values_list('item', flat=True)), [self.f['pen'].pk])

    def test_partner_with_trades(self):
        fs.make_voucher('SALES', self.f['seller'], D, 'SHIPMENT', 1, 10_000, self.u)
        c = up.validate(self.start([('미수금', 'C001', None, None, None, 11_000)]).rows, self.u)[0]
        self.assertIn('두 번 셉니다', ' '.join(c['errors']))

    def test_counting_warehouse(self):
        b = self.start([GOOD[0]])
        ds.open_count(self.f['wh'], D, self.u)
        with self.assertRaisesMessage(BusinessError, '실사 중'):
            up.confirm_upload(b.pk, self.u)
        self.assertFalse(StockLedger.objects.exists())


class PayrollGapTest(only_setup(PayrollConfirmTest)):
    def test_books_and_payroll_order(self):
        fs.close_period('202703', self.boss, kind='ATTEND')
        run = ps.run_payroll('202703', PAY, self.boss)
        with self.assertRaisesMessage(BusinessError, '확정하지 않은 것'):
            acc.open_books(dt.date(2027, 4, 1), 1_000, self.boss)
        cf.confirm_payroll(run.pk, self.boss)
        with self.assertRaisesMessage(BusinessError, '이미 있습니다'):          # 3월 급여는 3월 장부에 적혔어야 한다
            acc.open_books(dt.date(2027, 3, 1), 1_000, self.boss)
        with self.assertRaisesMessage(BusinessError, '2027-04 급여가 없습니다'):
            acc.open_books(dt.date(2027, 5, 1), 1_000, self.boss, payable=10_000_000, withheld=0)
        net = ps.net(run, self.e)
        acc.open_books(dt.date(2027, 4, 1), 1_000, self.boss, payable=net, withheld=0)
        with self.assertRaisesMessage(BusinessError, '장부 시작일'):
            cf.record_payouts(run.pk, dt.date(2027, 3, 31), {self.e: net}, self.boss)
        cf.record_payouts(run.pk, PAY, {self.e: net}, self.boss)
        self.assertEqual(acc.balance('253'), 0)

    def test_run_before_books_is_refused(self):
        fs.close_period('202703', self.boss, kind='ATTEND')
        acc.open_books(dt.date(2027, 4, 1), 1_000, self.boss)                # 급여를 아직 이 ERP 로 하지 않을 때
        run = ps.run_payroll('202703', PAY, self.boss)
        with self.assertRaisesMessage(BusinessError, '장부 시작일'):
            cf.confirm_payroll(run.pk, self.boss)

    def test_correction_that_nets_to_zero(self):
        b = self.hire('E002', dt.date(2027, 1, 4))
        acc.open_books(dt.date(2027, 3, 1), 1_000, self.boss)
        run = self.confirmed()
        dd.adjust(self.e, '202703', 'HEALTH', 'ADD', 5_000, '바뀐 공제', self.boss)
        dd.adjust(b, '202703', 'HEALTH', 'ADD', -5_000, '바뀐 공제', self.boss)
        c = cf.make_correction(run.pk, dt.date(2027, 5, 10), '두 사람 공제가 바뀌어 있었음', self.boss)
        n = JournalEntry.objects.count()
        self.assertEqual(sum(l.amount for l in c.lines.all()), 0)
        cf.confirm_payroll(c.pk, self.boss)
        self.assertEqual(Payslip.objects.filter(run=c).count(), 2)            # 명세서는 두 사람 모두에게 나간다
        self.assertEqual(JournalEntry.objects.count(), n)

    def test_tax_table_starting_above_zero(self):
        """국세청 표는 세금이 없는 낮은 급여를 싣지 않고 77만 원에서 시작한다."""
        day = dt.date(2029, 1, 1)
        dd.load_tax_table([(770_000, 775_000, [0, 0]), (775_000, None, [1_000, 0])], day, '시험')
        low = TaxBracket.objects.get(period__contains=day, wage__contains=500_000, family=1)
        self.assertEqual((low.tax, low.wage.upper), (0, 770_000))
        with self.assertRaisesMessage(BusinessError, '앞 구간이 빠지지'):
            dd.load_tax_table([(2_000_000, None, [20_000, 0])], dt.date(2030, 1, 1), '앞이 잘린 표')

    def test_audit_hides_pay(self):
        dd.adjust(self.e, '202703', 'EXTRA', 'ADD', 123_456, '격려금', self.boss)
        u = User.objects.create_user('auditor', password='pw-12345678')
        u.user_permissions.add(Permission.objects.get(codename='view_auditlog'))
        self.client.force_login(u)
        r = self.client.get(reverse('audit_list'))
        self.assertContains(r, 'PAY_ADJUST')
        self.assertNotContains(r, '123456')
        self.client.force_login(self.boss)
        self.assertContains(self.client.get(reverse('audit_list')), '123456')


del ApprovalRuleTest, FlowTest, LeaveTest, PayrollConfirmTest        # 여기서 다시 돌지 않게
