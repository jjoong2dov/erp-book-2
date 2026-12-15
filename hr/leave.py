"""2권 15장: 연차(입사일 기준). 근로기준법 제60조를 이 책의 예제 범위로 옮긴 것이다.

- 1년 출근율이 80% 미만이면(개근한 달마다 1일) 자동 판정하지 않고 멈춘다.
- 1년 미만: 1개월 개근하면 1일. 입사 뒤 1년 동안 최대 11일. 입사일부터 1년 안에 써야 한다.
- 1년 동안 80% 이상 출근: 15일. 1년이 지난 다음 날(입사 기념일)에 생기고, 그날 재직 중이어야 한다.
- 3년 이상: 최초 1년을 넘는 계속 근로 2년마다 1일 더해 최대 25일.
- 1년 단위 연차는 생긴 날부터 1년 안에 쓴다. 남은 날의 수당·사용 촉진은 이 책 범위 밖(사람이 판단).
- 휴직 기간이 낀 해의 출근율은 사유에 따라 다르게 본다 → 이 코드는 휴직이 낀 기간을 자동 판정하지 않고 멈춘다.
법이 바뀌거나 해석이 다른 경우가 있으므로 실제 적용 전에 고용노동부 안내·노무 전문가 확인이 필요하다.
"""
import datetime as dt
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum

from common.services import BusinessError, audit, next_doc_no

from . import services as hs
from .models import DailyAttendance, Employee, LeaveGrant, LeaveRequest, LeaveUse


def add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    import calendar
    return dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def add_years(d, n):
    try:
        return d.replace(year=d.year + n)
    except ValueError:            # 2월 29일
        return d.replace(year=d.year + n, day=28)


def annual_days(years_done):
    """계속 근로 years_done 년을 채운 뒤 생기는 연차 일수(1년 → 15, 3년 → 16, 5년 → 17 … 최대 25)."""
    return min(15 + (years_done - 1) // 2, 25)


def _leave_days(emp, start, end):
    """[start, end) 에 승인된 휴가를 쓴 근무일(출근으로 본다)."""
    days = set()
    for r in LeaveRequest.objects.filter(employee=emp, status='APPROVED', start_date__lt=end, end_date__gte=start):
        d = r.start_date
        while d <= r.end_date:
            if start <= d < end:
                days.add(d)
            d += dt.timedelta(1)
    return days


def _attendance(emp, start, end):
    """[start, end) 의 소정 근로일 수와 출근한 날 수. 근태 계산이 안 된 근무일이 있으면 멈춘다."""
    work = hs.workdays(emp, start, end - dt.timedelta(1))
    rows = {d.work_date: d for d in DailyAttendance.objects.filter(employee=emp, work_date__gte=start,
                                                                     work_date__lt=end)}
    leave = _leave_days(emp, start, end)
    missing = [d for d in work if d not in rows and d not in leave]
    if missing:
        raise BusinessError(f'{missing[0]} 근태가 계산되지 않았습니다. 근태부터 계산하세요.')
    present = sum(1 for d in work if d in leave or rows[d].regular > 0)
    return len(work), present


def _has_absence(emp, start, end):
    from .models import LeaveOfAbsence
    from django.db.backends.postgresql.psycopg_any import DateRange
    return LeaveOfAbsence.objects.filter(employee=emp, period__overlap=DateRange(start, end)).exists()


@transaction.atomic
def grant_until(emp, today):
    """today 까지 생겨야 할 연차를 만든다(여러 번 불러도 같은 결과: uq_leave_grant).
    이미 줄이 있는 기간은 건너뛴다. 사람이 판정한 기간(judge_grant)도 줄이 남으므로 다음 기간으로 넘어간다."""
    emp = Employee.objects.select_for_update().get(pk=emp.pk)
    made = []
    done = set(LeaveGrant.objects.filter(employee=emp).values_list('kind', 'grant_date'))
    hire = emp.hire_date
    one_year = add_years(hire, 1)
    # 1년 미만: 매달 개근하면 1일
    for k in range(1, 12):
        start, end = add_months(hire, k - 1), add_months(hire, k)
        if end > today or not hs.employed_on(emp, end):
            break
        if ('MONTHLY', end) in done:
            continue
        if _has_absence(emp, start, end):
            raise BusinessError(f'{start}~{end} 에 휴직이 있어 자동으로 판정하지 않습니다. 사람이 확인하세요.')
        work, present = _attendance(emp, start, end)
        if work and present == work:
            g, created = LeaveGrant.objects.get_or_create(employee=emp, kind='MONTHLY', grant_date=end, defaults=dict(
                expire_date=one_year, days=Decimal('1'), note=f'{k}개월 개근'))
            made += [g] if created else []
    # 1년 단위: n 년째 근무를 마친 다음 날(입사 기념일)
    n = 1
    while add_years(hire, n) <= today:
        start, grant_day = add_years(hire, n - 1), add_years(hire, n)
        if not hs.employed_on(emp, grant_day):   # 1년을 채우고 그다음 날 재직 중이어야 생긴다
            break
        n += 1
        if ('ANNUAL', grant_day) in done:
            continue
        if _has_absence(emp, start, grant_day):
            raise BusinessError(f'{start}~{grant_day} 에 휴직이 있어 자동으로 판정하지 않습니다. 사람이 확인하세요.')
        work, present = _attendance(emp, start, grant_day)
        if work and present * 100 < work * 80:
            raise BusinessError(f'{start}~{grant_day} 출근율이 80% 미만이라 자동으로 판정하지 않습니다. 사람이 확인하세요.')
        if work:
            g, created = LeaveGrant.objects.get_or_create(employee=emp, kind='ANNUAL', grant_date=grant_day, defaults=dict(
                expire_date=add_years(grant_day, 1), days=Decimal(annual_days(n - 1)), note=f'{n - 1}년 근무'))
            made += [g] if created else []
    return made


@transaction.atomic
def judge_grant(emp, kind, grant_date, days, note, user):
    """자동으로 판정하지 않은 기간을 사람이 판정해 넣는다. 안 생긴다고 판정했으면 0일로 남긴다."""
    emp = Employee.objects.select_for_update().get(pk=emp.pk)
    if not note:
        raise BusinessError('판정한 이유를 적어 주세요.')
    months = {add_months(emp.hire_date, k) for k in range(1, 12)}
    years = {add_years(emp.hire_date, n) for n in range(1, 61)}
    if grant_date not in (months if kind == 'MONTHLY' else years):
        raise BusinessError(f'{emp.name} 의 연차가 생기는 날이 아닙니다. 입사일 {emp.hire_date} 에서 세어 고르세요.')
    if not hs.employed_on(emp, grant_date):
        raise BusinessError('재직 중이 아닌 날입니다.')
    if LeaveGrant.objects.filter(employee=emp, kind=kind, grant_date=grant_date).exists():
        raise BusinessError('그날 생긴 연차가 이미 있습니다.')
    expire = add_years(emp.hire_date, 1) if kind == 'MONTHLY' else add_years(grant_date, 1)
    g = LeaveGrant.objects.create(employee=emp, kind=kind, grant_date=grant_date, expire_date=expire, days=days, note=note)
    audit(user, 'LEAVE_JUDGE', g, after={'employee': emp.emp_no, 'grant_date': str(grant_date), 'days': str(days)})
    return g


def balance(emp, on_day):
    """on_day 에 쓸 수 있는 남은 연차."""
    total = Decimal(0)
    for g in LeaveGrant.objects.filter(employee=emp, grant_date__lte=on_day, expire_date__gt=on_day):
        used = g.uses.aggregate(s=Sum('days'))['s'] or 0
        total += g.days - used
    return total


def _request_days(emp, start, end, unit):
    if unit in ('AM', 'PM'):
        if start != end:
            raise BusinessError('반차는 하루만 신청합니다.')
        return Decimal('0.5') if hs.is_workday(emp, start) else Decimal(0)
    return Decimal(len(hs.workdays(emp, start, end)))


@transaction.atomic
def request_leave(emp, start, end, unit, reason, user):
    days = _request_days(emp, start, end, unit)
    if days <= 0:
        raise BusinessError('그 기간에 근무일이 없습니다.')
    _no_overlap(emp, start, end, ['SUBMITTED', 'APPROVED'])
    r = LeaveRequest.objects.create(doc_no=next_doc_no('LV', start), employee=emp, start_date=start, end_date=end,
                                    unit=unit, days=days, reason=reason, created_by=user, updated_by=user)
    audit(user, 'CREATE', r, after={'doc_no': r.doc_no, 'days': str(days)})
    return r


def _no_overlap(emp, start, end, statuses, but=None):
    if LeaveRequest.objects.filter(employee=emp, status__in=statuses, start_date__lte=end,
                                   end_date__gte=start).exclude(pk=but).exists():
        raise BusinessError('같은 기간에 이미 신청한 휴가가 있습니다.')


def _change(pk, allowed, new, user, action):
    r = LeaveRequest.objects.select_for_update().get(pk=pk)
    if r.status not in allowed:
        raise BusinessError(f'{r.get_status_display()} 상태에서는 할 수 없습니다.')
    r.status, r.updated_by = new, user
    r.save(update_fields=['status', 'updated_by', 'updated_at'])
    audit(user, action, r, after={'status': new})
    return r


@transaction.atomic
def submit_leave(pk, user):
    r = _change(pk, ['DRAFT', 'REJECTED'], 'SUBMITTED', user, 'SUBMIT')
    Employee.objects.select_for_update().get(pk=r.employee_id)
    _no_overlap(r.employee, r.start_date, r.end_date, ['SUBMITTED', 'APPROVED'], but=r.pk)
    return r


@transaction.atomic
def approve_leave(pk, user):
    """승인 = 연차 차감. 먼저 만료되는 발생분부터 쓴다. 직원 행을 잠가 같은 사람의 두 승인이 겹쳐도 넘치지 않게."""
    r = _change(pk, ['SUBMITTED'], 'APPROVED', user, 'APPROVE')
    from finance.services import ensure_period_open
    ensure_period_open(r.start_date, 'ATTEND')
    Employee.objects.select_for_update().get(pk=r.employee_id)
    _no_overlap(r.employee, r.start_date, r.end_date, ['APPROVED'], but=r.pk)     # 초안을 두 개 만들어 올린 경우
    need = r.days
    for g in LeaveGrant.objects.filter(employee=r.employee, grant_date__lte=r.start_date,
                                       expire_date__gt=r.end_date).order_by('expire_date', 'id'):
        left = g.days - (g.uses.aggregate(s=Sum('days'))['s'] or 0)
        take = min(left, need)
        if take > 0:
            LeaveUse.objects.create(request=r, grant=g, days=take)
            need -= take
        if need == 0:
            break
    if need > 0:
        raise BusinessError(f'남은 연차가 모자랍니다({r.days - need}일만 가능).')
    _recompute(r)
    return r


def _recompute(r):
    """이미 계산해 둔 날의 근태를 휴가에 맞춰 다시 계산한다. 근태 마감한 달이면 compute_day 가 거부한다."""
    from .attendance import compute_day
    for d in DailyAttendance.objects.filter(employee=r.employee, work_date__range=(r.start_date, r.end_date)):
        compute_day(r.employee, d.work_date)


def reject_leave(pk, user):
    return _change(pk, ['SUBMITTED'], 'REJECTED', user, 'REJECT')


def recall_leave(pk, user):
    return _change(pk, ['SUBMITTED'], 'DRAFT', user, 'RECALL')


@transaction.atomic
def cancel_leave(pk, user):
    """승인된 휴가 취소: 쓴 줄마다 음수 줄을 더해 되돌린다(근태 마감한 달은 거부)."""
    from finance.services import ensure_period_open
    r = _change(pk, ['APPROVED'], 'CANCELED', user, 'CANCEL')
    ensure_period_open(r.start_date, 'ATTEND')
    for u in list(r.uses.filter(days__gt=0)):
        LeaveUse.objects.create(request=r, grant=u.grant, days=-u.days)
    _recompute(r)
    return r
