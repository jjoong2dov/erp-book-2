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


def _at(day, t):
    return timezone.make_aware(dt.datetime.combine(day, t))


def _night(day):
    """그날 근로와 겹칠 수 있는 야간 구간: 전날 22시~그날 06시, 그날 22시~다음 날 06시."""
    return [(_at(day - dt.timedelta(1), dt.time(22)), _at(day, dt.time(6))),
            (_at(day, dt.time(22)), _at(day + dt.timedelta(1), dt.time(6)))]


def _presence(emp, day):
    """그날 출근(IN)~퇴근(OUT) 구간. 출근은 그날 0시부터, 퇴근은 다음 날 정오까지 본다(밤샘 근무)."""
    lo, hi = _at(day, dt.time(0)), _at(day + dt.timedelta(1), dt.time(12))
    ps = list(Punch.objects.filter(employee=emp, at__gte=lo, at__lt=hi).order_by('at', 'id'))
    ins = [p.at for p in ps if p.kind == 'IN' and p.at < _at(day + dt.timedelta(1), dt.time(0))]
    if not ins:
        return None, None, []
    first_in = ins[0]
    outs = [p.at for p in ps if p.kind == 'OUT' and p.at > first_in]
    if not outs:
        return first_in, None, []          # 퇴근 기록이 없으면 인정 시간 0(사람이 MANUAL 로 보충)
    last_out = outs[-1]
    return first_in, last_out, [(first_in, last_out)]


@transaction.atomic
def compute_day(emp, day):
    """하루 근태를 다시 계산해 저장한다. 근태 마감한 달은 거부."""
    from finance.services import ensure_period_open
    ensure_period_open(day, 'ATTEND')
    emp = Employee.objects.select_related('schedule').get(pk=emp.pk)
    sch = emp.schedule
    holidays = set(Holiday.objects.filter(day=day).values_list('day', flat=True))
    workday = hs.is_workday(emp, day, holidays)
    first_in, last_out, present = _presence(emp, day)
    window = [(_at(day, sch.start_time), _at(day, sch.end_time))]
    lunch = [(_at(day, dt.time(12)), _at(day, dt.time(12)) + dt.timedelta(minutes=sch.break_minutes))]
    approved = [(o.start, o.end) for o in OvertimeRequest.objects.filter(employee=emp, work_date=day,
                                                                         status='APPROVED')]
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


def punch(emp, at, kind, by=None, reason=''):
    """출퇴근 기록 넣기. 손으로 넣으면 사유가 꼭 있어야 하고(DB CHECK), 감사 기록을 남긴다."""
    from finance.services import ensure_period_open
    ensure_period_open(timezone.localtime(at).date(), 'ATTEND')
    p = Punch.objects.create(employee=emp, at=at, kind=kind, source='MANUAL' if by else 'DEVICE',
                             reason=reason, created_by=by)
    if by:
        audit(by, 'PUNCH', emp, after={'at': at.isoformat(), 'kind': kind, 'reason': reason})
    return p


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


def approve_ot(pk, user):
    o = _ot_change(pk, ['SUBMITTED'], 'APPROVED', user, 'APPROVE')
    from finance.models import PeriodClose
    if not PeriodClose.objects.filter(kind='ATTEND', yyyymm__gte=o.work_date.strftime('%Y%m')).exists():
        compute_day(o.employee, o.work_date)        # 이미 지난 날이면 근태를 바로 다시 계산
    return o


def reject_ot(pk, user):
    return _ot_change(pk, ['SUBMITTED'], 'REJECTED', user, 'REJECT')


def recall_ot(pk, user):
    return _ot_change(pk, ['SUBMITTED'], 'DRAFT', user, 'RECALL')
