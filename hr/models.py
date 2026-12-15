"""2권 5장: 직원과 근무 달력.

직원(Employee)과 로그인 계정(User)은 다르다. 물류 직원처럼 로그인하지 않는 사람도 근태·급여 대상이고,
퇴사한 사람의 계정은 막아도 직원 기록(입사일·급여 이력)은 남아야 한다.
주민등록번호는 저장하지 않는다(처리 근거가 있는 별도 업무에서 다룰 일, 책 5장 참고).
"""
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateRangeField, RangeOperators
from django.db import models
from django.db.models import F, Q

from accounts.models import Department, User
from common.models import Stamped


class WorkSchedule(models.Model):
    """근무 형태. 이 책의 예제는 '통상 근무' 하나(주 40시간, 1일 8시간)만 계산한다."""
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=50)
    start_time = models.TimeField()          # 09:00
    end_time = models.TimeField()            # 18:00
    break_minutes = models.PositiveSmallIntegerField()   # 휴게 60분
    workdays = models.CharField(max_length=7, default='1111100')   # 월~일, 1=근무일

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(end_time__gt=F('start_time')), name='ck_schedule_time'),
            models.CheckConstraint(condition=Q(workdays__regex=r'^[01]{7}$'), name='ck_schedule_workdays'),
        ]

    def __str__(self):
        return self.name


class Holiday(models.Model):
    """휴일 달력. 공휴일·대체공휴일은 해마다 정부 발표를 보고 넣는다(코드에 박지 않는다)."""
    PUBLIC, COMPANY = 'PUBLIC', 'COMPANY'
    day = models.DateField(unique=True)
    name = models.CharField(max_length=50)
    kind = models.CharField(max_length=8, choices=[(PUBLIC, '공휴일'), (COMPANY, '회사 휴일')])

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(kind__in=['PUBLIC', 'COMPANY']), name='ck_holiday_kind')]


class Employee(Stamped):
    emp_no = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=50)
    user = models.OneToOneField(User, on_delete=models.PROTECT, null=True, blank=True, related_name='employee')
    position_code = models.CharField(max_length=30, blank=True)
    schedule = models.ForeignKey(WorkSchedule, on_delete=models.PROTECT)
    hire_date = models.DateField()
    retire_date = models.DateField(null=True, blank=True)   # 마지막 근무일

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(retire_date__isnull=True) | Q(retire_date__gte=F('hire_date')),
                                              name='ck_employee_dates')]

    def __str__(self):
        return f'{self.emp_no} {self.name}'


class DeptAssignment(Stamped):
    """소속 이력. [시작일, 끝날 다음 날) — 끝을 비우면 지금도 소속. 한 사람의 기간은 겹칠 수 없다."""
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='assignments')
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name='+')
    period = DateRangeField()

    class Meta:
        constraints = [ExclusionConstraint(name='ex_assignment_period',
                                           expressions=[('employee', RangeOperators.EQUAL),
                                                        ('period', RangeOperators.OVERLAPS)])]


class LeaveOfAbsence(Stamped):
    """휴직 기간. 근무일과 무급 계산에서 빠진다. 연차는 휴직 사유마다 세는 법이 달라 자동으로 판정하지 않는다(15장)."""
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='absences')
    period = DateRangeField()
    reason = models.CharField(max_length=100)

    class Meta:
        constraints = [ExclusionConstraint(name='ex_absence_period',
                                           expressions=[('employee', RangeOperators.EQUAL),
                                                        ('period', RangeOperators.OVERLAPS)])]


# ---- 2권 14장: 근태 ----

class Punch(models.Model):
    """출퇴근 원기록. 기계(DEVICE)에서 오거나 사람이 사유를 적고 넣는다(MANUAL). 고치거나 지우지 않는다."""
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='punches')
    at = models.DateTimeField()
    kind = models.CharField(max_length=3, choices=[('IN', '출근'), ('OUT', '퇴근')])
    source = models.CharField(max_length=6, default='DEVICE', db_default='DEVICE')
    reason = models.CharField(max_length=100, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(kind__in=['IN', 'OUT']), name='ck_punch_kind'),
            models.CheckConstraint(condition=Q(source='DEVICE') | (Q(source='MANUAL') & ~Q(reason='')),
                                   name='ck_punch_manual_reason'),
        ]
        indexes = [models.Index(fields=['employee', 'at'], name='ix_punch_emp_at')]


class OvertimeRequest(Stamped):
    """초과 근무 신청. 결재가 끝난 시간만 연장·휴일 근로로 인정한다(인정 범위는 실제 출퇴근과 겹치는 부분)."""
    DRAFT, SUBMITTED, APPROVED, REJECTED, CANCELED = 'DRAFT', 'SUBMITTED', 'APPROVED', 'REJECTED', 'CANCELED'
    STATUSES = [(DRAFT, '작성'), (SUBMITTED, '결재 중'), (APPROVED, '승인'), (REJECTED, '반려'), (CANCELED, '취소')]
    doc_no = models.CharField(max_length=20, unique=True)
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='overtime_requests')
    work_date = models.DateField()
    start = models.DateTimeField()
    end = models.DateTimeField()
    reason = models.CharField(max_length=200)
    status = models.CharField(max_length=10, choices=STATUSES, default=DRAFT, db_default=DRAFT)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(end__gt=F('start')), name='ck_ot_time'),
                       models.CheckConstraint(condition=Q(status__in=['DRAFT', 'SUBMITTED', 'APPROVED', 'REJECTED',
                                                                      'CANCELED']), name='ck_ot_status')]


class DailyAttendance(models.Model):
    """하루 근태 계산 결과(분). 원기록·신청에서 다시 계산할 수 있는 값이라, 근태 마감 전까지는 덮어쓴다."""
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='days')
    work_date = models.DateField()
    is_workday = models.BooleanField()
    first_in = models.DateTimeField(null=True, blank=True)
    last_out = models.DateTimeField(null=True, blank=True)
    regular = models.PositiveIntegerField(default=0)        # 소정 근로 인정(최대 480)
    short = models.PositiveIntegerField(default=0)          # 지각·조퇴·결근으로 모자란 소정 근로
    leave = models.PositiveIntegerField(default=0)          # 승인된 휴가(종일 480, 반차 240). 깎지 않는다
    overtime = models.PositiveIntegerField(default=0)       # 연장(근무일, 승인된 시간)
    night = models.PositiveIntegerField(default=0)          # 야간(22~06시, 인정된 근로 중)
    holiday = models.PositiveIntegerField(default=0)        # 휴일 근로 8시간까지
    holiday_over8 = models.PositiveIntegerField(default=0)  # 휴일 근로 8시간 넘는 부분
    computed_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['employee', 'work_date'], name='uq_daily_attendance'),
                       models.CheckConstraint(condition=Q(regular__lte=480), name='ck_daily_regular')]


# ---- 2권 15장: 휴가와 연차 ----

class LeaveGrant(models.Model):
    """연차 발생 한 건. 발생분마다 쓸 수 있는 기간(만료일)이 다르므로 한 줄씩 둔다."""
    MONTHLY, ANNUAL = 'MONTHLY', 'ANNUAL'
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='leave_grants')
    kind = models.CharField(max_length=8, choices=[(MONTHLY, '1년 미만 월 단위'), (ANNUAL, '1년 단위')])
    grant_date = models.DateField()
    expire_date = models.DateField()         # 이날부터는 못 쓴다
    days = models.DecimalField(max_digits=4, decimal_places=1)
    note = models.CharField(max_length=100, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['employee', 'kind', 'grant_date'], name='uq_leave_grant'),
                       models.CheckConstraint(condition=Q(days__gte=0), name='ck_leave_grant_days'),
                       models.CheckConstraint(condition=Q(expire_date__gt=F('grant_date')), name='ck_leave_grant_expire')]


class LeaveRequest(Stamped):
    """휴가 신청(결재 종류 LV). 반차(AM/PM)는 예제 회사의 규정이다(법정 단위가 아님)."""
    DRAFT, SUBMITTED, APPROVED, REJECTED, CANCELED = 'DRAFT', 'SUBMITTED', 'APPROVED', 'REJECTED', 'CANCELED'
    STATUSES = [(DRAFT, '작성'), (SUBMITTED, '결재 중'), (APPROVED, '승인'), (REJECTED, '반려'), (CANCELED, '취소')]
    doc_no = models.CharField(max_length=20, unique=True)
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='leave_requests')
    start_date = models.DateField()
    end_date = models.DateField()
    unit = models.CharField(max_length=3, choices=[('DAY', '종일'), ('AM', '오전 반차'), ('PM', '오후 반차')],
                            default='DAY')
    days = models.DecimalField(max_digits=4, decimal_places=1)
    reason = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default=DRAFT, db_default=DRAFT)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(end_date__gte=F('start_date')), name='ck_leave_dates'),
            models.CheckConstraint(condition=Q(unit='DAY') | Q(end_date=F('start_date')), name='ck_leave_half_one_day'),
            models.CheckConstraint(condition=Q(days__gt=0), name='ck_leave_days'),
        ]


class LeaveUse(models.Model):
    """어느 발생분에서 며칠을 썼나(먼저 만료되는 발생분부터). 취소는 음수 줄."""
    request = models.ForeignKey(LeaveRequest, on_delete=models.PROTECT, related_name='uses')
    grant = models.ForeignKey(LeaveGrant, on_delete=models.PROTECT, related_name='uses')
    days = models.DecimalField(max_digits=4, decimal_places=1)

    class Meta:
        constraints = [models.CheckConstraint(condition=~Q(days=0), name='ck_leave_use_days')]
