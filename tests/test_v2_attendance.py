"""2권 14장: 근태와 초과 근무."""
import datetime as dt

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from accounts.models import Department, User
from approval import services as ap
from common.services import BusinessError
from finance import services as fs
from hr import attendance as at
from hr import services as hs
from hr.models import DailyAttendance, Holiday, Punch, WorkSchedule


def t(m, d, hh, mm=0):
    return timezone.make_aware(dt.datetime(2027, m, d, hh, mm))


class AttendanceTest(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('boss', password='pw-12345678')
        self.lead = User.objects.create_user('lead', password='pw-12345678')
        self.u = User.objects.create_user('jung', password='pw-12345678')
        dept = Department.objects.create(code='L10', name='물류팀')
        sch = WorkSchedule.objects.create(code='NORMAL', name='통상 근무', start_time=dt.time(9),
                                          end_time=dt.time(18), break_minutes=60)
        self.e = hs.hire('E001', '정물류', dept, dt.date(2027, 1, 4), sch, self.admin, user=self.u)

    def day(self, m, d, ins, outs):
        at.punch(self.e, t(m, d, *ins), 'IN')
        at.punch(self.e, outs if isinstance(outs, dt.datetime) else t(m, d, *outs), 'OUT')
        return at.compute_day(self.e, dt.date(2027, m, d))

    def ot(self, m, d, s, e):
        o = at.request_overtime(self.e, dt.date(2027, m, d), s, e, '입고 몰림', self.u)
        ap.approve(ap.submit_doc('OT', o.pk, [self.lead], self.u).pk, self.lead)
        return o

    def test_normal_day(self):
        d = self.day(3, 2, (8, 50), (18, 5))
        self.assertEqual((d.regular, d.short, d.overtime, d.night), (480, 0, 0, 0))

    def test_late_and_unapproved_overtime(self):
        d = self.day(3, 3, (9, 30), (21, 0))         # 30분 지각, 21시까지 있었지만 신청 없음
        self.assertEqual((d.regular, d.short, d.overtime), (450, 30, 0))

    def test_approved_overtime_and_night(self):
        self.ot(3, 4, t(3, 4, 18), t(3, 4, 23))
        d = self.day(3, 4, (9, 0), (22, 30))         # 신청은 23시까지지만 22:30 퇴근 → 실제 겹침만
        self.assertEqual((d.regular, d.overtime, d.night), (480, 270, 30))

    def test_overtime_approved_after_the_day(self):
        d = self.day(3, 5, (9, 0), (20, 0))
        self.assertEqual(d.overtime, 0)
        self.ot(3, 5, t(3, 5, 18), t(3, 5, 20))      # 다음 날 승인되면 다시 계산된다
        d.refresh_from_db()
        self.assertEqual(d.overtime, 120)

    def test_holiday_work(self):
        Holiday.objects.create(day=dt.date(2027, 3, 1), name='삼일절', kind='PUBLIC')
        self.ot(3, 1, t(3, 1, 8), t(3, 1, 20))
        d = self.day(3, 1, (8, 0), (20, 0))          # 12시간 - 휴게 1시간 = 11시간
        self.assertEqual((d.is_workday, d.holiday, d.holiday_over8, d.regular), (False, 480, 180, 0))

    def test_overnight_shift_night_minutes(self):
        self.ot(3, 8, t(3, 8, 18), t(3, 9, 2))
        d = self.day(3, 8, (9, 0), t(3, 9, 2))       # 다음 날 02시 퇴근
        self.assertEqual((d.overtime, d.night), (480, 240))

    def test_manual_punch_needs_reason(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Punch.objects.create(employee=self.e, at=t(3, 2, 9), kind='IN', source='MANUAL')
        at.punch(self.e, t(3, 2, 9), 'IN', by=self.admin, reason='출입증 분실')

    def test_closed_month(self):
        self.day(3, 2, (9, 0), (18, 0))
        late = at.request_overtime(self.e, dt.date(2027, 3, 2), t(3, 2, 18), t(3, 2, 20), '마감 뒤 승인', self.u)
        doc = ap.submit_doc('OT', late.pk, [self.lead], self.u)
        fs.close_period('202703', self.admin)
        with self.assertRaisesMessage(BusinessError, '근태가 계산되지 않았습니다'):     # 빠진 근무일이 있으면 마감하지 않는다
            fs.close_period('202703', self.admin, kind='ATTEND')
        at.compute_month(self.e, '202703')
        DailyAttendance.objects.filter(is_workday=False).delete()
        self.ot(3, 7, t(3, 7, 9), t(3, 7, 18))                                       # 일요일 근무: 저장된 줄이 없어도
        at.punch(self.e, t(3, 7, 9), 'IN')
        at.punch(self.e, t(3, 7, 18), 'OUT')
        fs.close_period('202703', self.admin, kind='ATTEND')
        self.assertEqual(at.month_summary(self.e, '202703')['holiday'], 480)          # 마감할 때 계산된다
        with self.assertRaisesMessage(BusinessError, '마감된 기간'):
            at.compute_day(self.e, dt.date(2027, 3, 2))
        with self.assertRaisesMessage(BusinessError, '마감된 기간'):
            at.punch(self.e, t(3, 3, 9), 'IN', by=self.admin, reason='보충')
        with self.assertRaisesMessage(BusinessError, '마감된 기간'):                  # 승인만 되고 급여에서 빠지는 일이 없다
            ap.approve(doc.pk, self.lead)

    def test_overlapping_approvals_counted_once(self):
        self.ot(3, 4, t(3, 4, 18), t(3, 4, 20))
        self.ot(3, 4, t(3, 4, 19), t(3, 4, 21))
        self.assertEqual(self.day(3, 4, (9, 0), (21, 0)).overtime, 180)                # 18~21시 세 시간

    def test_next_morning_is_not_todays_leaving(self):
        at.punch(self.e, t(3, 2, 9), 'IN')
        at.punch(self.e, t(3, 2, 18), 'OUT')
        at.punch(self.e, t(3, 3, 8), 'IN')
        at.punch(self.e, t(3, 3, 11), 'OUT')                                           # 다음 날 오전 조퇴
        self.assertEqual(at.compute_day(self.e, dt.date(2027, 3, 2)).last_out, t(3, 2, 18))

    def test_punch_refreshes_and_is_append_only(self):
        at.punch(self.e, t(3, 2, 9), 'IN')
        d = at.compute_day(self.e, dt.date(2027, 3, 2))
        self.assertEqual(d.regular, 0)                                                 # 퇴근 기록이 없다
        at.punch(self.e, t(3, 2, 18), 'OUT', by=self.admin, reason='퇴근 체크 누락')
        d.refresh_from_db()
        self.assertEqual(d.regular, 480)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Punch.objects.filter(employee=self.e).update(at=t(3, 2, 8))
        with self.assertRaises(IntegrityError), transaction.atomic():
            Punch.objects.filter(employee=self.e).delete()

    def test_month_summary(self):
        self.day(3, 2, (9, 0), (18, 0))
        self.day(3, 3, (10, 0), (18, 0))
        s = at.month_summary(self.e, '202703')
        self.assertEqual((s['regular'], s['short'], s['days']), (900, 60, 2))
