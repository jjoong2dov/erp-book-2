"""2권 5장: 직원과 근무 달력."""
import datetime as dt

from django.db import IntegrityError, transaction
from django.db.backends.postgresql.psycopg_any import DateRange
from django.test import TestCase

from accounts.models import Department, User
from common.services import BusinessError
from hr import services as hs
from hr.models import DeptAssignment, Holiday, WorkSchedule


def day(m, d):
    return dt.date(2027, m, d)


def normal():
    return WorkSchedule.objects.create(code='NORMAL', name='통상 근무', start_time=dt.time(9),
                                       end_time=dt.time(18), break_minutes=60)


class EmployeeTest(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('boss', password='pw-12345678')
        self.sales = Department.objects.create(code='S10', name='영업1팀')
        self.logi = Department.objects.create(code='L10', name='물류팀')
        self.sch = normal()

    def test_employee_without_login(self):
        e = hs.hire('E001', '정물류', self.logi, day(1, 4), self.sch, self.admin)
        self.assertIsNone(e.user)
        self.assertEqual(hs.assignment_on(e, day(3, 1)).department, self.logi)

    def test_transfer_keeps_history_and_syncs_user(self):
        u = User.objects.create_user('kim', password='pw-12345678', department=self.sales)
        e = hs.hire('E002', '김영업', self.sales, day(1, 4), self.sch, self.admin, user=u)
        hs.transfer(e, self.logi, day(3, 2), self.admin, today=day(3, 2))
        u.refresh_from_db()
        self.assertEqual(u.department, self.logi)                       # 오늘 발령은 바로 반영
        self.assertEqual(hs.assignment_on(e, day(1, 4)).department, self.sales)   # 지난 소속은 그대로
        self.assertEqual(DeptAssignment.objects.filter(employee=e).count(), 2)

    def test_future_transfer_applies_on_that_day(self):
        u = User.objects.create_user('kim', password='pw-12345678', department=self.sales)
        e = hs.hire('E002', '김영업', self.sales, day(1, 4), self.sch, self.admin, user=u)
        future = day(3, 12)
        hs.transfer(e, self.logi, future, self.admin, today=day(3, 2))
        u.refresh_from_db()
        self.assertEqual(u.department, self.sales)                      # 아직은 그대로
        self.assertEqual(hs.sync_departments(future), 1)
        u.refresh_from_db()
        self.assertEqual(u.department, self.logi)

    def test_overlapping_assignment_blocked_by_db(self):
        e = hs.hire('E001', '정물류', self.logi, day(1, 4), self.sch, self.admin)
        with self.assertRaises(IntegrityError), transaction.atomic():
            DeptAssignment.objects.create(employee=e, department=self.sales, period=DateRange(day(2, 1), None))

    def test_retire_closes_assignment_and_account(self):
        u = User.objects.create_user('kim', password='pw-12345678', department=self.sales)
        e = hs.hire('E002', '김영업', self.sales, day(1, 4), self.sch, self.admin, user=u)
        hs.retire_employee(e, day(6, 30), self.admin, today=day(6, 30))
        u.refresh_from_db()
        self.assertFalse(u.is_active)
        self.assertIsNone(hs.assignment_on(e, day(7, 1)))
        self.assertEqual(hs.assignment_on(e, day(6, 30)).department, self.sales)
        with self.assertRaisesMessage(BusinessError, '퇴사일 뒤로는'):
            hs.transfer(e, self.logi, day(7, 2), self.admin)

    def test_superuser_account_cannot_be_linked(self):
        with self.assertRaisesMessage(BusinessError, '관리자 계정은'):
            hs.hire('E009', '누구', self.sales, day(1, 4), self.sch, User.objects.create_user('insa', password='pw-12345678'), user=self.admin)

    def test_future_retirement_blocks_account_next_day(self):
        u = User.objects.create_user('kim', password='pw-12345678', department=self.sales)
        e = hs.hire('E002', '김영업', self.sales, day(1, 4), self.sch, self.admin, user=u)
        hs.retire_employee(e, day(6, 30), self.admin, today=day(6, 10))
        active = lambda: User.objects.get(pk=u.pk).is_active
        with self.assertRaisesMessage(BusinessError, '이미 퇴사'):
            hs.retire_employee(e, day(7, 31), self.admin, today=day(6, 10))
        self.assertTrue(active())                                       # 마지막 근무일까지는 로그인할 수 있다
        self.assertEqual(hs.apply_dates(day(6, 30)), (0, []))
        self.assertEqual(hs.apply_dates(day(7, 1)), (0, [(e, [])]))
        self.assertFalse(active())
        self.assertEqual(hs.apply_dates(day(7, 1)), (0, []))            # 여러 번 돌려도 같다

    def test_reserved_retirement_can_move_earlier(self):
        e = hs.hire('E002', '김영업', self.sales, day(1, 4), self.sch, self.admin)
        hs.retire_employee(e, day(6, 30), self.admin, today=day(6, 1))
        hs.retire_employee(e, day(6, 15), self.admin, today=day(6, 15))
        e.refresh_from_db()
        self.assertEqual((e.retire_date, hs.assignment_on(e, day(6, 16))), (day(6, 15), None))

    def test_hire_next_month_keeps_account_department(self):
        u = User.objects.create_user('kim', password='pw-12345678', department=self.sales)
        hs.hire('E002', '김영업', self.logi, day(4, 1), self.sch, self.admin, user=u, today=day(3, 2))
        self.assertEqual(User.objects.get(pk=u.pk).department, self.sales)
        hs.apply_dates(day(4, 1))
        self.assertEqual(User.objects.get(pk=u.pk).department, self.logi)

    def test_admin_retire_closes_employee_too(self):
        u = User.objects.create_user('kim', password='pw-12345678', department=self.sales)
        e = hs.hire('E002', '김영업', self.sales, day(1, 4) - dt.timedelta(365), self.sch, self.admin, user=u)
        self.client.force_login(self.admin)
        self.client.post('/admin/accounts/user/', {'action': 'retire_today', '_selected_action': [u.pk]})
        e.refresh_from_db()
        self.assertEqual(e.retire_date, dt.date.today())
        self.assertFalse(User.objects.get(pk=u.pk).is_active)

    def test_workdays(self):
        e = hs.hire('E001', '정물류', self.logi, day(3, 3), self.sch, self.admin)
        Holiday.objects.create(day=day(3, 1), name='삼일절', kind='PUBLIC')       # 2027-03-01 월요일
        Holiday.objects.create(day=day(3, 12), name='창립기념일', kind='COMPANY')
        hs.add_absence(e, day(3, 17), day(3, 18), '개인 사정', self.admin)
        got = hs.workdays(e, day(3, 1), day(3, 19))
        # 3/1 공휴일, 3/2 입사 전, 3/6·7 주말, 3/12 회사 휴일, 3/13·14 주말, 3/17·18 휴직
        self.assertEqual([d.day for d in got], [3, 4, 5, 8, 9, 10, 11, 15, 16, 19])
