"""2권 16장: 급여 계산 구조(지급)."""
import datetime as dt

from django.db import IntegrityError, transaction
from django.db.backends.postgresql.psycopg_any import DateRange
from django.test import TestCase
from django.utils import timezone

from accounts.models import Department, User
from approval import services as ap
from common.services import BusinessError
from finance import services as fs
from hr import attendance as at
from hr import leave as lv
from hr import services as hs
from hr.models import DailyAttendance, Holiday, LeaveGrant, WorkSchedule
from payroll import services as ps
from .payroll_rates import test_profile, test_rates
from payroll.models import PayRule

PAY_DATE = dt.date(2027, 4, 10)


def t(d, hh, mm=0):
    return timezone.make_aware(dt.datetime(2027, 3, d, hh, mm))


class PayrollTest(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('boss', password='pw-12345678')
        self.lead = User.objects.create_user('lead', password='pw-12345678')
        self.u = User.objects.create_user('jung', password='pw-12345678')
        self.dept = Department.objects.create(code='L10', name='물류팀')
        self.sch = WorkSchedule.objects.create(code='NORMAL', name='통상 근무', start_time=dt.time(9),
                                               end_time=dt.time(18), break_minutes=60)
        Holiday.objects.create(day=dt.date(2027, 3, 1), name='삼일절', kind='PUBLIC')
        self.e = self.hire('E001', dt.date(2027, 1, 4), self.u)

    def hire(self, no, day, user=None):
        e = hs.hire(no, no, self.dept, day, self.sch, self.admin, user=user)
        ps.set_pay(e, 'BASE', 2_090_000, day)          # 통상시급 10,000원
        return e

    def month(self, e, special=None):
        """3월 근무일마다 09~18시. special 은 {일: (출근 시각, 퇴근 시각) 또는 None(결근)}."""
        special = special or {}
        days = {d.day: (t(d.day, 9), t(d.day, 18)) for d in hs.workdays(e, dt.date(2027, 3, 1), dt.date(2027, 3, 31))}
        days.update(special)
        for span in days.values():
            if span:
                at.punch(e, span[0], 'IN')
                at.punch(e, span[1], 'OUT')
        at.compute_month(e, '202703')

    def ot(self, d, s, e):
        o = at.request_overtime(self.e, dt.date(2027, 3, d), s, e, '입고 몰림', self.u)
        ap.approve(ap.submit_doc('OT', o.pk, [self.lead], self.u).pk, self.lead)

    def lines(self, e=None):
        return {c: a for c, a, _ in ps.compute_employee(e or self.e, '202703')}

    def test_plain_month(self):
        self.month(self.e)
        self.assertEqual(self.lines(), {'BASE': 2_090_000})

    def test_overtime_night_holiday(self):
        self.ot(2, t(2, 18), t(2, 23))
        self.ot(1, t(1, 8), t(1, 20))
        self.month(self.e, {2: (t(2, 9), t(2, 23)), 1: (t(1, 8), t(1, 20))})
        self.assertEqual(self.lines(), {
            'BASE': 2_090_000,
            'OT_PAY': 75_000,          # 5시간 × 1.5
            'NIGHT_PAY': 5_000,        # 22~23시 1시간 × 0.5
            'HOL_PAY': 120_000,        # 8시간 × 1.5
            'HOL_PAY8': 60_000,        # 3시간 × 2.0
        })

    def test_late_and_absent(self):
        self.month(self.e, {2: (t(2, 9, 30), t(2, 18)), 3: None})
        self.assertEqual(self.lines()['ABSENT_DED'], -85_000)      # 30분 + 8시간

    def test_paid_leave_not_deducted(self):
        LeaveGrant.objects.create(employee=self.e, kind='MONTHLY', grant_date=dt.date(2027, 2, 4),
                                  expire_date=dt.date(2028, 1, 4), days=2)
        self.month(self.e, {3: None, 4: (t(4, 14), t(4, 18))})
        self.assertEqual(self.lines()['ABSENT_DED'], -120_000)
        rs = []
        for d, unit in ((3, 'DAY'), (4, 'AM')):                    # 뒤늦게 승인돼도 근태가 다시 계산된다
            r = lv.request_leave(self.e, dt.date(2027, 3, d), dt.date(2027, 3, d), unit, '', self.u)
            ap.approve(ap.submit_doc('LV', r.pk, [self.lead], self.u).pk, self.lead)
            rs.append(r)
        self.assertEqual(self.lines(), {'BASE': 2_090_000})
        lv.cancel_leave(rs[0].pk, self.u)
        self.assertEqual(self.lines()['ABSENT_DED'], -80_000)

    def test_mid_month_hire_and_absence(self):
        e2 = self.hire('E002', dt.date(2027, 3, 16))
        self.month(e2)
        self.assertEqual(self.lines(e2), {'BASE': 1_078_710})      # 2,090,000 × 16/31
        hs.add_absence(self.e, dt.date(2027, 3, 22), dt.date(2027, 4, 30), '개인 휴직', self.admin)
        self.month(self.e)
        self.assertEqual(self.lines(), {'BASE': 1_415_806})        # 2,090,000 × 21/31

    def test_raise_in_the_middle(self):
        ps.set_pay(self.e, 'BASE', 2_400_000, dt.date(2027, 3, 16))
        self.month(self.e)
        self.assertEqual(self.lines()['BASE'], 1_011_290 + 1_238_710)

    def test_overtime_uses_wage_of_that_day(self):
        """20일부터 시급이 20,000 → 10,000원으로 내려가도, 12일 연장은 그날 시급으로."""
        e = self.e
        ps.set_pay(e, 'BASE', 4_180_000, dt.date(2027, 3, 1))
        ps.set_pay(e, 'BASE', 2_090_000, dt.date(2027, 3, 20))
        self.ot(12, t(12, 18), t(12, 20))
        self.ot(22, t(22, 18), t(22, 20))
        self.month(e, {12: (t(12, 9), t(12, 20)), 22: (t(22, 9), t(22, 20))})
        self.assertEqual(self.lines()['OT_PAY'], 60_000 + 30_000)

    def test_split_month_rounds_once(self):
        ps.set_pay(self.e, 'BASE', 2_090_010, dt.date(2027, 3, 11))      # 10일 674,193.5… + 21일 1,415,813.2…
        self.month(self.e)
        self.assertEqual(self.lines()['BASE'], 2_090_007)                # 따로 반올림해 더하면 2,090,007이 아닐 수 있다

    def test_missing_base_pay_stops(self):
        e = hs.hire('E009', '기본급 늦음', self.dept, dt.date(2027, 3, 2), self.sch, self.admin)
        ps.set_pay(e, 'BASE', 2_090_000, dt.date(2027, 3, 10))
        ps.set_pay(e, 'POSITION', 100_000, dt.date(2027, 3, 2))               # 다른 수당이 있어도 기본급이 빠진 날은 잡는다
        self.month(e)
        with self.assertRaisesMessage(BusinessError, '2027-03-02 에 쓸 기본급이 없습니다'):
            ps.compute_employee(e, '202703')

    def test_rate_of_the_day_worked(self):
        ps.set_rule('OT_RATE', '1', dt.date(2027, 3, 16), '시험용', dt.date(2027, 3, 1))
        self.ot(2, t(2, 18), t(2, 20))
        self.ot(16, t(16, 18), t(16, 20))
        self.month(self.e, {2: (t(2, 9), t(2, 20)), 16: (t(16, 9), t(16, 20))})
        self.assertEqual(self.lines()['OT_PAY'], 30_000 + 40_000)        # 2시간 × 1.5, 2시간 × 2.0

    def test_missing_attendance_stops(self):
        self.month(self.e)
        DailyAttendance.objects.filter(work_date=dt.date(2027, 3, 10)).delete()
        with self.assertRaisesMessage(BusinessError, '2027-03-10 근태가 계산되지 않았습니다'):
            self.lines()

    def test_run_needs_attend_close_and_can_rerun(self):
        test_rates()
        test_profile(self.e, dt.date(2027, 1, 4))
        self.month(self.e)
        with self.assertRaisesMessage(BusinessError, '근태 마감을 먼저'):
            ps.run_payroll('202703', PAY_DATE, self.admin)
        fs.close_period('202703', self.admin, kind='ATTEND')
        ps.run_payroll('202703', PAY_DATE, self.admin)
        run = ps.run_payroll('202703', PAY_DATE, self.admin)       # 다시 돌려도 줄이 늘지 않는다
        self.assertEqual(run.lines.filter(item__kind='EARN').count(), 1)
        self.assertEqual(ps.gross(run, self.e), 2_090_000)
        run.status = 'CONFIRMED'
        run.save()
        with self.assertRaisesMessage(BusinessError, '확정된 급여'):
            ps.run_payroll('202703', PAY_DATE, self.admin)

    def test_rule_periods(self):
        ps.set_rule('OT_RATE', '0.7', dt.date(2028, 1, 1), '회사 규정', dt.date(2026, 12, 15))
        self.assertEqual(float(ps.rule('OT_RATE', dt.date(2027, 12, 31))), 0.5)
        self.assertEqual(float(ps.rule('OT_RATE', dt.date(2028, 1, 1))), 0.7)
        with self.assertRaisesMessage(BusinessError, '규칙 OT_RATE'):
            ps.rule('OT_RATE', dt.date(2020, 1, 1))
        with self.assertRaises(IntegrityError), transaction.atomic():
            PayRule.objects.create(key='OT_RATE', value=1, period=DateRange(dt.date(2027, 5, 1), None),
                                   source='겹침', checked_on=dt.date(2026, 12, 15))
