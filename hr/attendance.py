"""2권 14장: 근태 계산.

이 책이 계산하는 범위(통상 근무 09:00~18:00, 휴게 12:00~13:00, 주 5일)
- 소정 근로: 근무일에 실제로 있던 시간 중 09~18시(휴게 제외), 최대 480분. 모자라면 short(지각·조퇴·결근).
- 연장: 근무일에 소정 근무 시간 밖에서 일한 시간 중 '승인된 초과 근무 신청' 시간과 겹치는 부분만.
- 휴일 근로: 근무일이 아닌 날, 승인된 신청과 실제 출퇴근이 겹치는 부분. 8시간까지와 넘는 부분을 나눈다.
- 야간: 인정된 근로(소정·연장·휴일) 중 22:00~다음 날 06:00.
연장·야간·휴일 가산을 어떻게 돈으로 바꿀지는 16장(급여). 법 해석이 필요한 경우(포괄임금, 교대 근무,
휴게를 다르게 쓰는 날 등)는 이 책 범위 밖이다.
"""
import datetime as dt

from django.db import transaction
from django.utils import timezone

from common.services import BusinessError, audit, next_doc_no

from . import services as hs
from .models import DailyAttendance, Employee, Holiday, LeaveRequest, OvertimeRequest, Punch

MIN = dt.timedelta(minutes=1)


def _minutes(spans):
    return int(sum(((b - a) for a, b in spans), dt.timedelta()) / MIN)


def _overlap(a, b):
    """두 구간 목록의 겹침."""
    out = []
    for s1, e1 in a:
        for s2, e2 in b:
            s, e = max(s1, s2), min(e1, e2)
            if s < e:
                out.append((s, e))
    return out


def _minus(a, b):
    """구간 목록 a 에서 b 를 뺀다."""
    out = list(a)
    for s2, e2 in b:
        nxt = []
        for s1, e1 in out:
            if e2 <= s1 or e1 <= s2:
                nxt.append((s1, e1))
                continue
            if s1 < s2:
                nxt.append((s1, s2))
            if e2 < e1:
                nxt.append((e2, e1))
        out = nxt
    return out


def _union(spans):
    """겹치거나 맞닿은 구간을 하나로. 같은 시간을 두 번 승인받아도 한 번만 센다."""
    out = []
    for s, e in sorted(spans):
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def _at(day, t):
    return timezone.make_aware(dt.datetime.combine(day, t))


def _night(day):
    """그날 근로와 겹칠 수 있는 야간 구간: 전날 22시~그날 06시, 그날 22시~다음 날 06시."""
    return [(_at(day - dt.timedelta(1), dt.time(22)), _at(day, dt.time(6))),
            (_at(day, dt.time(22)), _at(day + dt.timedelta(1), dt.time(6)))]


def _presence(emp, day):
    """그날 출근(IN)~퇴근(OUT) 구간. 밤샘 근무가 있어 퇴근은 다음 날 정오까지 찾되,
    이미 퇴근한 뒤의 다음 날 기록이나 다음 날 출근 뒤의 기록은 그날 것이 아니다."""
    lo, hi = _at(day, dt.time(0)), _at(day + dt.timedelta(1), dt.time(12))
    ps = list(Punch.objects.filter(employee=emp, at__gte=lo, at__lt=hi).order_by('at', 'id'))
    ins = [p.at for p in ps if p.kind == 'IN' and p.at < _at(day + dt.timedelta(1), dt.time(0))]
    if not ins:
        return None, None, []
    first_in = ins[0]
    last_out, inside, midnight = None, True, _at(day + dt.timedelta(1), dt.time(0))
    for p in ps:
        if p.at <= first_in:
            continue
        if p.at >= midnight and (p.kind == 'IN' or not inside):
            break
        inside = p.kind == 'IN'
        if p.kind == 'OUT':
            last_out = p.at
    if last_out is None:
        return first_in, None, []          # 퇴근 기록이 없으면 인정 시간 0(사람이 MANUAL 로 보충)
    return first_in, last_out, [(first_in, last_out)]


@transaction.atomic
def compute_day(emp, day):
    """하루 근태를 다시 계산해 저장한다. 근태 마감한 달은 거부."""
    from finance.services import ensure_period_open
    ensure_period_open(day, 'ATTEND')
    # 같은 사람의 신청 두 건이 동시에 승인돼도 한 번에 하나씩 계산한다
    emp = Employee.objects.select_for_update(of=('self',), no_key=True).select_related('schedule').get(pk=emp.pk)
    sch = emp.schedule
    holidays = set(Holiday.objects.filter(day=day).values_list('day', flat=True))
    workday = hs.is_workday(emp, day, holidays)
    first_in, last_out, present = _presence(emp, day)
    window = [(_at(day, sch.start_time), _at(day, sch.end_time))]
    lunch = [(_at(day, dt.time(12)), _at(day, dt.time(12)) + dt.timedelta(minutes=sch.break_minutes))]
    approved = _union([(o.start, o.end) for o in OvertimeRequest.objects.filter(employee=emp, work_date=day,
                                                                                status='APPROVED')])
    regular = overtime = holiday = over8 = short = leave = 0
    worked = []
    if workday:
        reg_spans = _minus(_overlap(present, window), lunch)
        lv = LeaveRequest.objects.filter(employee=emp, status='APPROVED', start_date__lte=day, end_date__gte=day)
        leave = min(sum(480 if r.unit == 'DAY' else 240 for r in lv), 480)      # 15장: 승인된 휴가
        regular = min(_minutes(reg_spans), 480 - leave)
        short = 480 - leave - regular
        ot_spans = _overlap(_minus(present, window), approved)
        overtime = _minutes(ot_spans)
        worked = reg_spans + ot_spans
    elif hs.employed_on(emp, day):
        hol_spans = _minus(_overlap(present, approved), lunch)
        total = _minutes(hol_spans)
        holiday, over8 = min(total, 480), max(total - 480, 0)
        worked = hol_spans
    night = _minutes(_overlap(worked, _night(day)))
    d, _ = DailyAttendance.objects.update_or_create(
        employee=emp, work_date=day,
        defaults=dict(is_workday=workday, first_in=first_in, last_out=last_out, regular=regular, short=short, leave=leave,
                      overtime=overtime, night=night, holiday=holiday, holiday_over8=over8))
    return d


@transaction.atomic
def compute_month(emp, yyyymm):
    y, m = int(yyyymm[:4]), int(yyyymm[4:])
    d = dt.date(y, m, 1)
    out = []
    while d.month == m:
        if hs.employed_on(emp, d):
            out.append(compute_day(emp, d))
        d += dt.timedelta(1)
    return out


def month_summary(emp, yyyymm):
    y, m = int(yyyymm[:4]), int(yyyymm[4:])
    qs = DailyAttendance.objects.filter(employee=emp, work_date__year=y, work_date__month=m)
    keys = ['regular', 'short', 'leave', 'overtime', 'night', 'holiday', 'holiday_over8']
    s = {k: sum(getattr(d, k) for d in qs) for k in keys}
    s['days'] = qs.count()
    return s


@transaction.atomic
def punch(emp, at, kind, by=None, reason=''):
    """출퇴근 기록 넣기. 손으로 넣으면 사유가 꼭 있어야 하고(DB CHECK), 감사 기록을 남긴다."""
    from finance.services import ensure_period_open
    day = timezone.localtime(at).date()
    eve = day - dt.timedelta(1)
    ensure_period_open(day, 'ATTEND')
    before = _presence(emp, eve)
    p = Punch.objects.create(employee=emp, at=at, kind=kind, source='MANUAL' if by else 'DEVICE',
                             reason=reason, created_by=by)
    if by:
        audit(by, 'PUNCH', emp, after={'at': at.isoformat(), 'kind': kind, 'reason': reason})
    if _presence(emp, eve) != before:                 # 밤샘 퇴근이면 전날 근태가 바뀐다
        ensure_period_open(eve, 'ATTEND')             # 전날이 마감한 달이면 넣지 않는다(기록만 남고 급여에서 빠지는 일이 없게)
        _refresh(emp, eve)
    _refresh(emp, day)
    return p


def _refresh(emp, day):
    """이미 계산해 둔 날이면 다시 계산한다. 아직 계산 전이면 그냥 둔다(오지 않은 날을 결근으로 적지 않게)."""
    from finance.models import PeriodClose
    closed = PeriodClose.objects.filter(kind='ATTEND', yyyymm__gte=day.strftime('%Y%m')).exists()
    if not closed and DailyAttendance.objects.filter(employee=emp, work_date=day).exists():
        compute_day(emp, day)


def check_before_close(yyyymm):
    """근태 마감 직전: 재직자의 근무일이 모두 계산돼 있어야 하고, 계산된 날과 승인된 초과 근무가 있는 날은 원기록에서 다시 계산한다."""
    from .leave import request_days
    y, m = int(yyyymm[:4]), int(yyyymm[4:])
    first = dt.date(y, m, 1)
    last = (first + dt.timedelta(31)).replace(day=1) - dt.timedelta(1)
    for emp in Employee.objects.filter(hire_date__lte=last).order_by('emp_no'):
        have = list(DailyAttendance.objects.filter(employee=emp, work_date__range=(first, last))
                    .values_list('work_date', flat=True))
        missing = [d for d in hs.workdays(emp, first, last) if d not in have]
        if missing:
            raise BusinessError(f'{emp.name} {missing[0]} 근태가 계산되지 않았습니다. 계산한 뒤 마감하세요.')
        for r in LeaveRequest.objects.filter(employee=emp, status='APPROVED', start_date__lte=last, end_date__gte=first):
            if request_days(emp, r.start_date, r.end_date, r.unit) != r.days:
                raise BusinessError(f'{emp.name} 의 휴가 {r.doc_no} 는 승인한 뒤 휴일이나 휴직이 바뀌었습니다. 취소하고 다시 신청하세요.')
        # 휴일은 저장된 줄이 없을 수 있다. 승인된 휴일 근무가 빠진 채 마감되지 않게 함께 계산한다
        asked = OvertimeRequest.objects.filter(employee=emp, status='APPROVED', work_date__range=(first, last))
        for d in sorted({*have, *asked.values_list('work_date', flat=True)}):
            compute_day(emp, d)


# ---- 초과 근무 신청(결재 종류 OT) ----

@transaction.atomic
def request_overtime(emp, day, start, end, reason, user):
    if end <= start:
        raise BusinessError('끝 시각이 시작 시각보다 늦어야 합니다.')
    if (end - start) > dt.timedelta(hours=12):
        raise BusinessError('한 번에 12시간을 넘는 신청은 받지 않습니다. 나눠서 신청하세요.')
    o = OvertimeRequest.objects.create(doc_no=next_doc_no('OT', day), employee=emp, work_date=day, start=start,
                                       end=end, reason=reason, created_by=user, updated_by=user)
    audit(user, 'CREATE', o, after={'doc_no': o.doc_no})
    return o


def _ot_change(pk, allowed, new, user, action):
    o = OvertimeRequest.objects.select_for_update().get(pk=pk)
    if o.status not in allowed:
        raise BusinessError(f'{o.get_status_display()} 상태에서는 할 수 없습니다.')
    o.status, o.updated_by = new, user
    o.save(update_fields=['status', 'updated_by', 'updated_at'])
    audit(user, action, o, after={'status': new})
    return o


def submit_ot(pk, user):
    return _ot_change(pk, ['DRAFT', 'REJECTED'], 'SUBMITTED', user, 'SUBMIT')


@transaction.atomic
def approve_ot(pk, user):
    o = _ot_change(pk, ['SUBMITTED'], 'APPROVED', user, 'APPROVE')
    from finance.services import ensure_period_open
    ensure_period_open(o.work_date, 'ATTEND')       # 마감한 달이면 승인하지 않는다(승인만 되고 급여에서 빠지는 일이 없게)
    _refresh(o.employee, o.work_date)               # 이미 지난 날이면 근태를 바로 다시 계산
    return o


def reject_ot(pk, user):
    return _ot_change(pk, ['SUBMITTED'], 'REJECTED', user, 'REJECT')


def recall_ot(pk, user):
    return _ot_change(pk, ['SUBMITTED'], 'DRAFT', user, 'RECALL')
