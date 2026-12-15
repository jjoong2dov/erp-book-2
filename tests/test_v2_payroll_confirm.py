"""2권 17장: 공제·확정·정정·지급·명세서."""
import datetime as dt

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from accounting import services as acc
from accounting.models import JournalEntry
from accounts.models import Department, User
from common.services import BusinessError
from finance import services as fs
from hr import attendance as at
from hr import services as hs
from hr.models import WorkSchedule
from payroll import confirm as cf
from payroll import deduct as dd
from payroll import services as ps
from payroll.models import PayLine, Payslip

from .payroll_rates import test_profile, test_rates

PAY = dt.date(2027, 4, 10)
JAN = dt.date(2027, 1, 4)


class PayrollConfirmTest(TestCase):
    def setUp(self):
        self.boss = User.objects.create_superuser('boss', password='pw-12345678')
        self.lead = User.objects.create_user('lead', password='pw-12345678')
        self.u = User.objects.create_user('jung', password='pw-12345678')
        self.dept = Department.objects.create(code='L10', name='물류팀')
        self.sch = WorkSchedule.objects.create(code='NORMAL', name='통상 근무', start_time=dt.time(9),
                                               end_time=dt.time(18), break_minutes=60)
        test_rates()
        self.e = self.hire('E001', JAN, self.u)

    def hire(self, no, day, user=None, **prof):
        e = hs.hire(no, f'직원{no}', self.dept, day, self.sch, self.boss, user=user)
        ps.set_pay(e, 'BASE', 2_090_000, day)
        test_profile(e, day, **prof)
        for d in hs.workdays(e, dt.date(2027, 3, 1), dt.date(2027, 3, 31)):
            for h, k in ((9, 'IN'), (18, 'OUT')):
                at.punch(e, timezone.make_aware(dt.datetime.combine(d, dt.time(h))), k)
        at.compute_month(e, '202703')
        return e

    def full(self, e=None):
        return {c: a for c, (a, _) in dd.compute_full(e or self.e, '202703', PAY).items()}

    def confirmed(self):
        fs.close_period('202703', self.boss, kind='ATTEND')
        return cf.confirm_payroll(ps.run_payroll('202703', PAY, self.boss).pk, self.boss)

    def test_deductions_by_hand(self):
        self.assertEqual(self.full(), {
            'BASE': 2_090_000,
            'NPS': 104_500, 'F_NPS': 104_500,           # 2,090,000(천 원 미만 버림) × 5%
            'HEALTH': 73_150, 'F_HEALTH': 73_150,       # × 3.5%
            'LTC': 9_500, 'F_LTC': 9_500,               # 73,150 × 13% = 9,509.5
            'EMPINS': 18_810, 'F_EMPINS': 24_030,       # × 0.9%, 회사는 + 5,225 → 5,220
            'INCTAX': 30_000, 'LOCTAX': 3_000,
        })

    def test_family_children_percent(self):
        dd.set_profile(self.e, dt.date(2027, 3, 1), family=2, children=1, tax_percent=80)
        r = self.full()
        self.assertEqual((r['INCTAX'], r['LOCTAX']), (8_000, 800))       # (20,000 - 10,000) × 80%
        dd.set_profile(self.e, dt.date(2027, 3, 2), family=3, children=2)
        self.assertNotIn('INCTAX', self.full())                          # 5,000 - 25,000 → 0

    def test_nps_bounds(self):
        dd.set_profile(self.e, dt.date(2027, 3, 1), nps_base=9_000_000)
        self.assertEqual(self.full()['NPS'], 300_000)
        dd.set_profile(self.e, dt.date(2027, 3, 2), nps_base=100_000)
        self.assertEqual(self.full()['NPS'], 20_000)

    def test_mid_month_hire_starts_insurance_next_month(self):
        r = self.full(self.hire('E002', dt.date(2027, 3, 2)))
        self.assertNotIn('NPS', r)
        self.assertNotIn('HEALTH', r)
        self.assertIn('EMPINS', r)
        self.assertIn('NPS', self.full(self.hire('E003', dt.date(2027, 3, 1))))

    def test_meal_limit(self):
        ps.set_pay(self.e, 'MEAL', 250_000, dt.date(2027, 3, 1))
        self.assertEqual(self.full()['EMPINS'], 19_260)                  # 과세 2,090,000 + 50,000

    def test_notice_and_year_end(self):
        dd.adjust(self.e, '202703', 'HEALTH', 'SET', 80_000, '공단 고지', self.boss)
        dd.adjust(self.e, '202703', 'YEAREND', 'ADD', -120_000, '2026년 연말정산 환급', self.boss)
        r = self.full()
        self.assertEqual((r['HEALTH'], r['LTC'], r['YEAREND']), (80_000, 10_400, -120_000))
        self.assertEqual(r['F_HEALTH'], 73_150)

    def test_wage_over_table_needs_input(self):
        ps.set_pay(self.e, 'POSITION', 5_000_000, dt.date(2027, 3, 1))
        with self.assertRaisesMessage(BusinessError, '칸이 없습니다'):
            self.full()
        dd.adjust(self.e, '202703', 'INCTAX', 'SET', 700_000, '표를 넘는 급여', self.boss)
        self.assertEqual(self.full()['LOCTAX'], 70_000)

    def test_unconfirmed_2027_rate_stops(self):
        from payroll.models import PayRule
        PayRule.objects.filter(key='HEALTH_RATE', source='시험용').delete()
        with self.assertRaisesMessage(BusinessError, '규칙 HEALTH_RATE'):
            self.full()

    def test_tax_table_gap_rejected(self):
        with self.assertRaisesMessage(BusinessError, '이어지지 않습니다'):
            dd.load_tax_table([(0, 100, [0]), (200, 300, [1])], dt.date(2028, 1, 1), '시험용')

    def test_small_tax_not_collected(self):
        prof = dd.PayProfile.objects.get(employee=self.e)
        prof.family, prof.children = 2, 1                                   # 20,000 - 10,000 = 10,000
        self.assertEqual(dd.income_tax(2_500_000, prof, PAY)[0], 10_000)
        dd.load_tax_table([(0, None, [990, 1_000])], dt.date(2027, 5, 1), '시험용')
        prof.children = 0
        self.assertEqual(dd.income_tax(1, prof, dt.date(2027, 5, 2))[0], 1_000)
        prof.family = 1
        self.assertEqual(dd.income_tax(1, prof, dt.date(2027, 5, 2))[0], 0)      # 천 원 미만은 걷지 않는다

    def test_tax_table_without_columns_rejected(self):
        with self.assertRaisesMessage(BusinessError, '가족 수 칸'):
            dd.load_tax_table([(0, None, [])], dt.date(2027, 6, 1), '시험용')

    def test_confirm_needs_attendance_closed(self):
        fs.close_period('202703', self.boss, kind='ATTEND')
        run = ps.run_payroll('202703', PAY, self.boss)
        fs.reopen_period('202703', self.boss, 'ATTEND', '출퇴근 누락')
        with self.assertRaisesMessage(BusinessError, '근태 마감이 풀려'):
            cf.confirm_payroll(run.pk, self.boss)

    def test_confirm_journal_payout_and_close(self):
        acc.open_books(dt.date(2027, 3, 1), 10_000_000, self.boss)
        fs.close_period('202703', self.boss)
        fs.close_period('202703', self.boss, kind='ATTEND')
        with self.assertRaisesMessage(BusinessError, '급여를 확정한 뒤'):
            fs.close_period('202703', self.boss, kind='PAYROLL')
        run = cf.confirm_payroll(ps.run_payroll('202703', PAY, self.boss).pk, self.boss)
        je = JournalEntry.objects.get(source_type='PAYROLL')
        self.assertEqual(je.entry_date, dt.date(2027, 3, 31))            # 비용은 일한 달
        self.assertEqual(acc.balance('801'), 2_090_000)
        self.assertEqual((acc.balance('817'), acc.balance('811')), (104_500, 106_680))
        self.assertEqual(acc.balance('254'), -238_960)
        self.assertEqual(ps.net(run, self.e), 1_851_040)
        self.assertEqual(acc.balance('253'), -(1_851_040 + 211_180))
        fs.close_period('202703', self.boss, kind='PAYROLL')
        fs.close_period('202703', self.boss, kind='BOOKS')
        self.assertEqual(len(cf.payout_diff(run)), 1)
        cf.record_payouts(run.pk, PAY, {self.e: 1_851_000}, self.boss)
        self.assertEqual(cf.payout_diff(run), [(self.e, 1_851_040, 1_851_000)])
        with self.assertRaisesMessage(BusinessError, '남은 지급액 40원'):
            cf.record_payouts(run.pk, PAY, {self.e: 100}, self.boss)
        cf.record_payouts(run.pk, PAY, {self.e: 40}, self.boss)
        self.assertEqual(cf.payout_diff(run), [])
        self.assertEqual(acc.balance('253'), -211_180)                   # 회사 부담 보험료만 남는다

    def test_changed_after_compute(self):
        fs.close_period('202703', self.boss, kind='ATTEND')
        run = ps.run_payroll('202703', PAY, self.boss)
        dd.adjust(self.e, '202703', 'HEALTH', 'SET', 80_000, '공단 고지', self.boss)
        with self.assertRaisesMessage(BusinessError, '계산한 뒤에 바뀐 값'):
            cf.confirm_payroll(run.pk, self.boss)

    def test_confirmed_is_immutable(self):
        run = self.confirmed()
        for act in (lambda: PayLine.objects.filter(run=run).update(amount=1), lambda: run.lines.first().delete(),
                    lambda: PayLine.objects.create(run=run, employee=self.e, item=run.lines.first().item, amount=1, basis=''),
                    lambda: run.save()):
            with self.assertRaises(IntegrityError), transaction.atomic():
                act()

    def test_correction(self):
        acc.open_books(dt.date(2027, 3, 1), 10_000_000, self.boss)
        run = self.confirmed()
        with self.assertRaisesMessage(BusinessError, '차이가 없습니다'):
            cf.make_correction(run.pk, dt.date(2027, 5, 10), '소급', self.boss)
        ps.set_pay(self.e, 'BASE', 2_190_000, dt.date(2027, 3, 1))       # 3월부터 10만 원 소급 인상
        c = cf.make_correction(run.pk, dt.date(2027, 5, 10), '소급 인상', self.boss)
        got = {l.item.code: l.amount for l in c.lines.all()}
        self.assertEqual(got, {'BASE': 100_000, 'EMPINS': 900, 'F_EMPINS': 1_150})
        cf.confirm_payroll(c.pk, self.boss)
        self.assertEqual(acc.balance('801'), 2_190_000)
        self.assertEqual(JournalEntry.objects.filter(source_type='PAYROLL').order_by('pk').last().entry_date,
                         dt.date(2027, 5, 10))
        with self.assertRaisesMessage(BusinessError, '차이가 없습니다'):
            cf.make_correction(run.pk, dt.date(2027, 5, 10), '또', self.boss)

    def test_negative_correction_and_refund(self):
        """지급 뒤 감액 정정: 돌려받을 금액만 음수로 기록된다."""
        acc.open_books(dt.date(2027, 3, 1), 10_000_000, self.boss)
        run = self.confirmed()
        full = ps.net(run, self.e)
        cf.record_payouts(run.pk, PAY, {self.e: full}, self.boss)
        dd.adjust(self.e, '202703', 'HEALTH', 'SET', 80_000, '공단 고지', self.boss)     # 공제가 6,850 + 장기요양 900 늘어난다
        c = cf.make_correction(run.pk, dt.date(2027, 5, 10), '고지액 반영', self.boss)
        cf.confirm_payroll(c.pk, self.boss)
        self.assertEqual(cf.payout_diff(run), [(self.e, full - 7_750, full)])
        for bad in (100, -7_751):
            with self.assertRaisesMessage(BusinessError, '남은 지급액 -7,750원'):
                cf.record_payouts(run.pk, dt.date(2027, 5, 10), {self.e: bad}, self.boss)
        cf.record_payouts(c.pk, dt.date(2027, 5, 10), {self.e: -7_750}, self.boss)
        self.assertEqual((cf.payout_diff(run), cf.payout_diff(c)), ([], []))
        self.assertEqual(acc.balance('103'), 10_000_000 - full + 7_750)
        self.assertEqual(acc.balance('253'), -211_180)

    def test_correction_before_payout_lowers_limit(self):
        run = self.confirmed()
        full = ps.net(run, self.e)
        dd.adjust(self.e, '202703', 'HEALTH', 'SET', 80_000, '공단 고지', self.boss)
        cf.confirm_payroll(cf.make_correction(run.pk, PAY, '고지액', self.boss).pk, self.boss)
        with self.assertRaisesMessage(BusinessError, '맞지 않습니다'):
            cf.record_payouts(run.pk, PAY, {self.e: full}, self.boss)
        cf.record_payouts(run.pk, PAY, {self.e: full - 7_750}, self.boss)
        self.assertEqual(cf.payout_diff(run), [])

    def test_ordinary_item_not_adjustable(self):
        with self.assertRaisesMessage(BusinessError, '고정 항목의 금액과 적용일'):
            dd.adjust(self.e, '202703', 'BASE', 'SET', 4_180_000, '누락', self.boss)
        dd.adjust(self.e, '202703', 'EXTRA', 'ADD', 100_000, '명절 격려금', self.boss)
        self.assertEqual(self.full()['EMPINS'], 19_710)                  # 과세 급여에 들어간다

    def test_correction_draft_blocks_its_book_month(self):
        run = self.confirmed()
        ps.set_pay(self.e, 'BASE', 2_190_000, dt.date(2027, 3, 1))
        c = cf.make_correction(run.pk, dt.date(2027, 5, 10), '소급', self.boss)
        cf.check_before_close('202703')                                  # 3월 장부와는 상관없다
        with self.assertRaisesMessage(BusinessError, '이달 급여를 확정한 뒤'):
            cf.check_before_close('202705')
        self.e.retire_date = dt.date(2027, 4, 30)
        self.e.save()
        with self.assertRaisesMessage(BusinessError, '확정하지 않은 급여'):
            cf.check_before_close('202705')
        cf.drop_correction(c.pk, self.boss)
        cf.check_before_close('202705')
        with self.assertRaisesMessage(BusinessError, '확정하지 않은 정정 급여만'):
            cf.drop_correction(run.pk, self.boss)

    def test_correction_into_closed_month_rejected(self):
        run = self.confirmed()
        ps.set_pay(self.e, 'BASE', 2_190_000, dt.date(2027, 3, 1))
        from finance.models import PeriodClose
        PeriodClose.objects.create(yyyymm='202705', kind='PAYROLL', closed_by=self.boss)
        with self.assertRaisesMessage(BusinessError, '마감된 기간'):
            cf.make_correction(run.pk, dt.date(2027, 5, 10), '소급', self.boss)
        self.assertFalse(run.corrections.exists())

    def test_open_books_asks_for_payroll_debts(self):
        self.confirmed()
        with self.assertRaisesMessage(BusinessError, '안 준 급여 1,851,040원'):
            acc.open_books(dt.date(2027, 4, 1), 10_000_000, self.boss)
        with self.assertRaisesMessage(BusinessError, '보다 적습니다'):
            acc.open_books(dt.date(2027, 4, 1), 10_000_000, self.boss, payable=0, withheld=0)
        acc.open_books(dt.date(2027, 4, 1), 10_000_000, self.boss, payable=1_851_040 + 211_180, withheld=238_960)
        run = ps.PayrollRun.objects.get()
        cf.record_payouts(run.pk, PAY, {self.e: 1_851_040}, self.boss)
        self.assertEqual((acc.balance('253'), acc.balance('254')), (-211_180, -238_960))

    def test_health_premium_bounds(self):
        dd.set_profile(self.e, dt.date(2027, 3, 1), health_base=1_000_000_000)
        self.assertEqual(self.full()['HEALTH'], 4_000_000)
        dd.set_profile(self.e, dt.date(2027, 3, 2), health_base=10_000)
        self.assertEqual(self.full()['HEALTH'], 10_000)

    def test_payslip_only_for_owner(self):
        self.confirmed()
        slip = Payslip.objects.get()
        self.client.force_login(self.lead)
        self.assertEqual(self.client.get(f'/payslips/{slip.pk}/').status_code, 404)
        self.assertNotContains(self.client.get('/payslips/'), 'E001')
        self.client.force_login(self.boss)
        self.client.get(f'/payslips/{slip.pk}/')
        slip.refresh_from_db()
        self.assertIsNone(slip.first_viewed_at)                          # 담당자가 본 것은 본인 확인이 아니다
        self.client.force_login(self.u)
        r = self.client.get(f'/payslips/{slip.pk}/')
        for text in ('E001', '2027-04-10', '2,090,000', '238,960', '1,851,040', '보수월액'):
            self.assertContains(r, text)
        self.assertNotContains(r, '(회사)')
        slip.refresh_from_db()
        self.assertIsNotNone(slip.first_viewed_at)
