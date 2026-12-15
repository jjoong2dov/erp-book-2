"""2권 15장: 휴가와 연차."""
import datetime as dt
from decimal import Decimal

from django.test import TestCase

from accounts.models import Department, User
from approval import services as ap
from common.services import BusinessError
from hr import leave as lv
from hr import services as hs
from hr.models import DailyAttendance, LeaveGrant, WorkSchedule

HIRE = dt.date(2027, 1, 4)     # 월요일


class LeaveTest(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('boss', password='pw-12345678')
        self.lead = User.objects.create_user('lead', password='pw-12345678')
        self.u = User.objects.create_user('jung', password='pw-12345678')
        dept = Department.objects.create(code='L10', name='물류팀')
        sch = WorkSchedule.objects.create(code='NORMAL', name='통상 근무', start_time=dt.time(9),
                                          end_time=dt.time(18), break_minutes=60)
        self.e = hs.hire('E001', '정물류', dept, HIRE, sch, self.admin, user=self.u)

    def attend(self, start, end, skip=()):
        """[start, end] 근무일에 모두 출근한 것으로(skip 은 결근)."""
        for d in hs.workdays(self.e, start, end):
            DailyAttendance.objects.create(employee=self.e, work_date=d, is_workday=True,
                                           regular=0 if d in skip else 480, short=480 if d in skip else 0)

    def leave(self, start, end, unit='DAY'):
        r = lv.request_leave(self.e, start, end, unit, '개인 사정', self.u)
        ap.approve(ap.submit_doc('LV', r.pk, [self.lead], self.u).pk, self.lead)
        r.refresh_from_db()
        return r

    def test_monthly_grants_first_year(self):
        absent = dt.date(2027, 3, 10)
        self.attend(HIRE, dt.date(2028, 1, 3), skip=[absent])
        made = lv.grant_until(self.e, dt.date(2028, 1, 3))
        # 2/4~3/3 개근, 3/4~4/3 결근 1일 → 그 달은 없음. 11개월 중 10일
        self.assertEqual(LeaveGrant.objects.filter(kind='MONTHLY').count(), 10)
        self.assertFalse(LeaveGrant.objects.filter(grant_date=dt.date(2027, 4, 4)).exists())
        self.assertEqual(lv.grant_until(self.e, dt.date(2028, 1, 3)), [])          # 다시 불러도 같음
        self.assertEqual(len(made), 10)

    def test_annual_grant_needs_next_day_employment(self):
        self.attend(HIRE, dt.date(2028, 1, 3))
        hs.retire_employee(self.e, dt.date(2028, 1, 3), self.admin)               # 1년 채운 날 퇴사
        lv.grant_until(self.e, dt.date(2028, 2, 1))
        self.assertFalse(LeaveGrant.objects.filter(kind='ANNUAL').exists())

    def test_annual_grant_and_days_by_years(self):
        self.attend(HIRE, dt.date(2028, 1, 3))
        lv.grant_until(self.e, dt.date(2028, 1, 4))
        g = LeaveGrant.objects.get(kind='ANNUAL')
        self.assertEqual((g.grant_date, g.days, g.expire_date), (dt.date(2028, 1, 4), 15, dt.date(2029, 1, 4)))
        self.assertEqual([lv.annual_days(n) for n in (1, 2, 3, 4, 5, 21, 30)], [15, 15, 16, 16, 17, 25, 25])

    def test_use_oldest_first_and_cancel(self):
        self.attend(HIRE, dt.date(2028, 1, 3))
        lv.grant_until(self.e, dt.date(2028, 1, 4))
        self.assertEqual(lv.balance(self.e, dt.date(2027, 12, 1)), 10)          # 12/4 에 11번째가 생긴다
        self.assertEqual(lv.balance(self.e, dt.date(2027, 12, 5)), 11)
        r = self.leave(dt.date(2027, 12, 6), dt.date(2027, 12, 8))                # 월~수 3일
        self.assertEqual(r.days, 3)
        first = r.uses.order_by('grant__expire_date', 'grant__grant_date').first().grant
        self.assertEqual(first.kind, 'MONTHLY')
        self.assertEqual(lv.balance(self.e, dt.date(2027, 12, 9)), 8)
        lv.cancel_leave(r.pk, self.u)
        self.assertEqual(lv.balance(self.e, dt.date(2027, 12, 9)), 11)

    def test_half_day_and_shortage(self):
        self.attend(HIRE, dt.date(2027, 3, 3))
        lv.grant_until(self.e, dt.date(2027, 3, 4))
        self.assertEqual(lv.balance(self.e, dt.date(2027, 3, 5)), 2)
        r = self.leave(dt.date(2027, 3, 5), dt.date(2027, 3, 5), 'PM')
        self.assertEqual(r.days, Decimal('0.5'))
        r2 = lv.request_leave(self.e, dt.date(2027, 3, 8), dt.date(2027, 3, 9), 'DAY', '', self.u)
        doc = ap.submit_doc('LV', r2.pk, [self.lead], self.u)
        with self.assertRaisesMessage(BusinessError, '모자랍니다'):
            ap.approve(doc.pk, self.lead)
        r2.refresh_from_db()
        self.assertEqual(r2.status, 'SUBMITTED')            # 승인 자체가 취소됨(같은 트랜잭션)

    def test_missing_attendance_stops(self):
        with self.assertRaisesMessage(BusinessError, '근태가 계산되지 않았습니다'):
            lv.grant_until(self.e, dt.date(2027, 3, 4))

    def test_two_drafts_for_same_day(self):
        self.attend(HIRE, dt.date(2027, 3, 3))
        lv.grant_until(self.e, dt.date(2027, 3, 4))
        a, b = (lv.request_leave(self.e, dt.date(2027, 3, 8), dt.date(2027, 3, 8), 'DAY', '', self.u) for _ in range(2))
        ap.submit_doc('LV', a.pk, [self.lead], self.u)
        with self.assertRaisesMessage(BusinessError, '이미 신청한 휴가'):
            ap.submit_doc('LV', b.pk, [self.lead], self.u)

    def test_person_judges_then_next_period_goes_on(self):
        hs.add_absence(self.e, dt.date(2027, 2, 10), dt.date(2027, 2, 12), '개인 사정', self.admin)
        self.attend(HIRE, dt.date(2027, 4, 3))
        with self.assertRaisesMessage(BusinessError, '사람이 확인하세요'):
            lv.grant_until(self.e, dt.date(2027, 4, 4))
        with self.assertRaisesMessage(BusinessError, '연차가 생기는 날이 아닙니다'):
            lv.judge_grant(self.e, 'MONTHLY', dt.date(2027, 3, 5), 0, '휴직으로 개근 아님', self.admin)
        lv.judge_grant(self.e, 'MONTHLY', dt.date(2027, 3, 4), 0, '휴직으로 개근 아님', self.admin)
        made = lv.grant_until(self.e, dt.date(2027, 4, 4))
        self.assertEqual([str(g.grant_date) for g in made], ['2027-02-04', '2027-04-04'])
        self.assertEqual(lv.balance(self.e, dt.date(2027, 4, 4)), 2)
