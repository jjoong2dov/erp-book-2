"""2권 5장: 입사·발령·휴직·퇴사와 근무일 계산."""
import datetime as dt

from django.db import transaction
from django.db.backends.postgresql.psycopg_any import DateRange

from common.services import BusinessError, audit

from .models import DeptAssignment, Employee, Holiday, LeaveOfAbsence

ONE = dt.timedelta(days=1)


@transaction.atomic
def hire(emp_no, name, dept, hire_date, schedule, by, user=None, position_code='', today=None):
    if user is not None and user.is_superuser and not by.is_superuser:
        raise BusinessError('관리자 계정은 관리자만 직원과 연결할 수 있습니다.')
    _attend_open(hire_date)
    e = Employee.objects.create(emp_no=emp_no, name=name, user=user, position_code=position_code,
                                schedule=schedule, hire_date=hire_date, created_by=by, updated_by=by)
    DeptAssignment.objects.create(employee=e, department=dept, period=DateRange(hire_date, None),
                                  created_by=by, updated_by=by)
    audit(by, 'HIRE', e, after={'emp_no': emp_no, 'dept': dept.code, 'hire_date': hire_date.isoformat()})
    if user is not None:
        _sync_user(e, today or dt.date.today())       # 다음 달 입사면 계정 부서는 그날 바뀐다(apply_hr_dates)
    return e


def _attend_open(day):
    """14장: 근태를 마감한 날의 재직·휴직은 바꾸지 않는다. 마감한 결근 공제와 급여의 일수 계산이 겹쳐 두 번 깎인다."""
    from finance.services import ensure_period_open
    ensure_period_open(day, 'ATTEND')


def _lock(emp):
    return Employee.objects.select_for_update().get(pk=emp.pk)


def assignment_on(emp, day):
    return DeptAssignment.objects.filter(employee=emp, period__contains=day).select_related('department').first()


@transaction.atomic
def transfer(emp, dept, day, by, today=None):
    """day 부터 dept 소속. 지금 기간을 day 앞에서 끊고 새 기간을 연다(미래 날짜 발령도 된다).
    today: 계정 부서를 맞출 기준일(시험에서 날짜를 정하려고 받는다. 보통은 비워 둔다)."""
    e = _lock(emp)
    if e.retire_date and day > e.retire_date:
        raise BusinessError('퇴사일 뒤로는 발령할 수 없습니다.')
    cur = DeptAssignment.objects.filter(employee=e, period__contains=day).first()
    if cur is None:
        raise BusinessError('그날 소속이 없습니다(입사 전이거나 이미 끝난 기간).')
    if DeptAssignment.objects.filter(employee=e, period__startswith__gt=day).exists():
        raise BusinessError('그 뒤에 이미 잡힌 발령이 있습니다. 나중 발령부터 취소하세요.')
    if cur.department_id == dept.pk:
        raise BusinessError('이미 그 부서 소속입니다.')
    if not dept.is_active:
        raise BusinessError('사용하지 않는 부서로 발령할 수 없습니다.')
    end = cur.period.upper
    if cur.period.lower == day:          # 같은 날 시작한 기간이면 부서만 바꾼다
        cur.department = dept
        cur.save(update_fields=['department'])
        new = cur
    else:
        cur.period = DateRange(cur.period.lower, day)
        cur.save(update_fields=['period'])
        new = DeptAssignment.objects.create(employee=e, department=dept, period=DateRange(day, end),
                                            created_by=by, updated_by=by)
    audit(by, 'TRANSFER', e, after={'dept': dept.code, 'from': day.isoformat()})
    _sync_user(e, today or dt.date.today())
    return new


def _sync_user(emp, today):
    """로그인 계정의 부서(데이터 범위가 쓰는 값)를 오늘 소속과 맞춘다. 미래 발령은 그날 sync_departments 가 맞춘다."""
    if emp.user_id is None:
        return
    a = assignment_on(emp, today)
    if a and emp.user.department_id != a.department_id:
        emp.user.department = a.department
        emp.user.save(update_fields=['department'])


def sync_departments(today, by=None):
    """매일 새벽 한 번: 오늘 시작하는 발령을 계정 부서에 반영. 바꾼 사람 수를 돌려준다."""
    n = 0
    for e in Employee.objects.filter(user__isnull=False).order_by('pk'):
        with transaction.atomic():
            e = _lock(e)              # 같은 순간의 발령과 줄을 세운다. 잠근 뒤에 읽어야 옛 소속으로 되돌리지 않는다
            before = e.user.department_id
            _sync_user(e, today)
            n += before != e.user.department_id
    return n


def apply_dates(today, by=None):
    """매일 새벽 한 번(manage.py apply_hr_dates): 오늘 시작하는 발령과, 어제까지 일한 사람의 계정 막기.
    돌려주는 값: (부서가 바뀐 계정 수, [(막은 직원, 그 사람 차례에서 멈춘 결재 목록)])"""
    from accounts.services import retire
    moved, blocked = sync_departments(today, by), []
    for e in Employee.objects.filter(retire_date__lt=today, user__is_active=True).select_related('user'):
        blocked.append((e, retire(e.user, e.retire_date, by)))
    return moved, blocked


@transaction.atomic
def add_absence(emp, start, end, reason, by):
    """휴직 [start, end] (end 포함)."""
    _attend_open(start)
    e = _lock(emp)
    if start < e.hire_date or (e.retire_date and end > e.retire_date):
        raise BusinessError('재직 기간 밖의 휴직입니다.')
    if end < start:
        raise BusinessError('휴직 끝날이 시작일보다 앞입니다.')
    a = LeaveOfAbsence.objects.create(employee=e, period=DateRange(start, end + ONE), reason=reason,
                                      created_by=by, updated_by=by)
    audit(by, 'ABSENCE', e, after={'start': start.isoformat(), 'end': end.isoformat()})
    return a


@transaction.atomic
def retire_employee(emp, last_day, by, today=None):
    """퇴사: 마지막 근무일을 적고 소속 기간을 닫는다. 계정이 있으면 1권 퇴사 처리(계정 막기)도 함께.
    마지막 근무일이 아직 안 왔으면 계정은 그대로 두고, 그다음 날 apply_hr_dates 가 막는다."""
    from accounts.services import retire
    _attend_open(last_day + ONE)
    e = _lock(emp)
    if e.retire_date and last_day >= e.retire_date:       # 예약한 퇴사를 앞당기는 것은 된다
        raise BusinessError('이미 퇴사 처리된 직원입니다.')
    if last_day < e.hire_date:
        raise BusinessError('퇴사일이 입사일보다 앞입니다.')
    if DeptAssignment.objects.filter(employee=e, period__startswith__gt=last_day).exists():
        raise BusinessError('퇴사일 뒤에 잡힌 발령이 있습니다. 먼저 취소하세요.')
    cur = DeptAssignment.objects.filter(employee=e, period__contains=last_day).first()
    if cur:
        cur.period = DateRange(cur.period.lower, last_day + ONE)
        cur.save(update_fields=['period'])
    e.retire_date = last_day
    e.save(update_fields=['retire_date'])
    audit(by, 'EMP_RETIRE', e, after={'retire_date': last_day.isoformat()})
    stuck = []
    if e.user_id and e.user.is_active and last_day <= (today or dt.date.today()):
        stuck = retire(e.user, last_day, by)
    return stuck


def employed_on(emp, day):
    return emp.hire_date <= day and (emp.retire_date is None or day <= emp.retire_date)


def is_workday(emp, day, holidays=None, absences=None):
    """소정 근무일인가: 재직 중 + 근무 형태의 근무 요일 + 휴일 아님 + 휴직 아님."""
    if not employed_on(emp, day):
        return False
    if emp.schedule.workdays[day.weekday()] != '1':
        return False
    if holidays is None:
        holidays = set(Holiday.objects.values_list('day', flat=True))
    if day in holidays:
        return False
    if absences is None:
        absences = list(LeaveOfAbsence.objects.filter(employee=emp).values_list('period', flat=True))
    return not any(p.lower <= day and (p.upper is None or day < p.upper) for p in absences)


def workdays(emp, start, end):
    """[start, end] 의 소정 근무일 목록(휴일 달력·휴직을 한 번만 읽는다)."""
    holidays = set(Holiday.objects.filter(day__range=(start, end)).values_list('day', flat=True))
    absences = list(LeaveOfAbsence.objects.filter(employee=emp).values_list('period', flat=True))
    out, d = [], start
    while d <= end:
        if is_workday(emp, d, holidays, absences):
            out.append(d)
        d += ONE
    return out
