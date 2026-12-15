"""2권 14·15장 화면: 근태, 초과 근무, 휴가."""
import datetime as dt

from django import forms
from django.contrib import messages
from django.db import transaction
from django.db.models import F, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from approval import services as ap
from common.screens import DateField, Pick, form_page, month_of, post_day, show_doc, show_list, today
from common.services import BusinessError
from common.web import guarded

from . import attendance as at, leave as lv, services as hs
from .models import DailyAttendance, Employee, LeaveGrant, LeaveRequest, OvertimeRequest


def _me(request):
    e = Employee.objects.filter(user=request.user).first()
    if e is None:
        raise BusinessError('직원으로 등록된 계정이 아닙니다. 인사 담당에게 문의하세요.')
    return e


def _hours(m):
    return f'{m / 60:.1f}' if m else ''


def _staff(ym):
    """그달에 하루라도 재직한 사람."""
    first = dt.date(int(ym[:4]), int(ym[4:]), 1)
    return Employee.objects.filter(hire_date__lt=lv.add_months(first, 1)).exclude(retire_date__lt=first).order_by('emp_no')


@guarded('hr.view_dailyattendance')
def attendance_month(request):
    ym = month_of(request)
    rows = []
    for e in _staff(ym):
        s = at.month_summary(e, ym)
        rows.append([(str(e), reverse('attendance_person', args=[e.pk]) + f'?m={ym[:4]}-{ym[4:]}'), s['days'],
                     *(_hours(s[k]) for k in ('regular', 'short', 'leave', 'overtime', 'night', 'holiday', 'holiday_over8'))])
    acts = [dict(label='이달 근태 계산', url=reverse('attendance_compute'), fields=[('m', '달', 'month', f'{ym[:4]}-{ym[4:]}')])
            ] if request.user.has_perm('hr.change_dailyattendance') else []
    return show_doc(request, '근태', tables=[('', ['직원', '계산한 날', '소정', '모자람', '휴가', '연장', '야간', '휴일', '휴일 8시간 넘음'], rows)],
                    actions=acts, month=ym, note='단위는 시간입니다. 달이 끝난 뒤 계산하고, 모자란 시간을 확인한 다음 근태 마감을 합니다.')


@require_POST
@guarded('hr.change_dailyattendance')
def attendance_compute(request):
    try:
        ym = dt.datetime.strptime(request.POST.get('m', ''), '%Y-%m').strftime('%Y%m')
    except ValueError:
        raise BusinessError('달을 고르세요.')
    if ym >= timezone.localdate().strftime('%Y%m'):
        raise BusinessError('아직 끝나지 않은 달입니다. 앞으로 올 날이 결근으로 계산됩니다.')
    with transaction.atomic():
        n = sum(len(at.compute_month(e, ym)) for e in _staff(ym))
    messages.success(request, f'{n}일치 근태를 계산했습니다.')
    return redirect(reverse('attendance_month') + f'?m={ym[:4]}-{ym[4:]}')


@guarded()
def attendance_person(request, pk):
    """본인 또는 근태 담당만."""
    e = get_object_or_404(Employee, pk=pk)
    if e.user_id != request.user.pk and not request.user.has_perm('hr.view_dailyattendance'):
        raise Http404
    ym = month_of(request)
    hm = lambda t: timezone.localtime(t).strftime('%m-%d %H:%M') if t else ''
    rows = [[str(d.work_date), '근무일' if d.is_workday else '휴일', hm(d.first_in), hm(d.last_out),
             *(_hours(getattr(d, k)) for k in ('regular', 'short', 'leave', 'overtime', 'night')), _hours(d.holiday + d.holiday_over8)]
            for d in DailyAttendance.objects.filter(employee=e, work_date__year=ym[:4], work_date__month=ym[4:]).order_by('work_date')]
    return show_list(request, f'{e.name} 근태', ['날짜', '구분', '출근', '퇴근', '소정', '모자람', '휴가', '연장', '야간', '휴일'], rows, month=ym,
                     new=('출퇴근 넣기', reverse('punch_new')) if request.user.has_perm('hr.add_punch') else None)


class DateTimeField(forms.DateTimeField):
    def __init__(self, label):
        super().__init__(label=label, widget=forms.DateTimeInput(attrs={'type': 'datetime-local'}))


class PunchForm(forms.Form):
    employee = Pick(Employee.objects.order_by('emp_no'), '직원')
    at = DateTimeField('시각')
    kind = forms.ChoiceField(choices=[('IN', '출근'), ('OUT', '퇴근')], label='구분')
    reason = forms.CharField(max_length=100, label='손으로 넣는 사유')


@guarded('hr.add_punch')
def punch_new(request):
    def do(c):
        at.punch(c['employee'], c['at'], c['kind'], by=request.user, reason=c['reason'])
        return 'attendance_person', c['employee'].pk
    return form_page(request, PunchForm(request.POST or None), '출퇴근 넣기', do, '넣었습니다. 이미 계산한 날이면 근태를 다시 계산하세요.')


# ---- 초과 근무와 휴가: 본인이 신청하고, 담당자는 모두 본다 ----

def _seen(request, model):
    if request.user.has_perm(f'hr.view_{model._meta.model_name}'):
        return model.objects.all()
    return model.objects.filter(employee__user=request.user)


@guarded()
def overtime_list(request):
    f = lambda t: timezone.localtime(t).strftime('%m-%d %H:%M')
    rows = [[(o.doc_no, reverse('overtime_detail', args=[o.pk])), o.employee.name, str(o.work_date), f'{f(o.start)} ~ {f(o.end)}',
             o.reason, o.get_status_display()]
            for o in _seen(request, OvertimeRequest).select_related('employee').order_by('-id')[:200]]
    return show_list(request, '초과 근무', ['번호', '직원', '날짜', '시간', '사유', '상태'], rows, new=('신청하기', reverse('overtime_new')),
                     note='승인된 시간과 실제 출퇴근이 겹치는 부분만 초과 근무로 인정합니다.')


class OvertimeForm(forms.Form):
    day = DateField('근무일')
    start = DateTimeField('시작')
    end = DateTimeField('끝')
    reason = forms.CharField(max_length=200, label='사유')


@guarded()
def overtime_new(request):
    me = _me(request)

    def do(c):
        o = at.request_overtime(me, c['day'], c['start'], c['end'], c['reason'], request.user)
        ap.submit_auto('OT', o.pk, request.user)
        return 'overtime_detail', o.pk
    return form_page(request, OvertimeForm(request.POST or None), '초과 근무 신청', do, '신청하고 결재를 올렸습니다.')


def _resend(o, request, name):
    if o.status in ('DRAFT', 'REJECTED') and o.created_by_id == request.user.pk:
        return [dict(label='다시 결재 올리기', url=reverse(name, args=[o.pk]))]
    return []


@guarded()
def overtime_detail(request, pk):
    o = get_object_or_404(_seen(request, OvertimeRequest), pk=pk)
    return show_doc(request, f'초과 근무 {o.doc_no}', o.get_status_display(),
                    [('직원', o.employee.name), ('날짜', str(o.work_date)), ('시작', timezone.localtime(o.start).strftime('%Y-%m-%d %H:%M')),
                     ('끝', timezone.localtime(o.end).strftime('%Y-%m-%d %H:%M')), ('사유', o.reason)],
                    actions=_resend(o, request, 'overtime_submit'))


@require_POST
@guarded()
def overtime_submit(request, pk):
    get_object_or_404(_seen(request, OvertimeRequest), pk=pk)
    ap.submit_auto('OT', pk, request.user)
    messages.success(request, '결재를 올렸습니다.')
    return redirect('overtime_detail', pk)


@guarded()
def leave_list(request):
    rows = [[(r.doc_no, reverse('leave_detail', args=[r.pk])), r.employee.name, f'{r.start_date} ~ {r.end_date}',
             r.get_unit_display(), r.days, r.get_status_display()]
            for r in _seen(request, LeaveRequest).select_related('employee').order_by('-id')[:200]]
    me = Employee.objects.filter(user=request.user).first()
    links = [('직원별 연차', reverse('leave_balance'))] if request.user.has_perm('hr.view_leavegrant') else []
    return show_list(request, '휴가', ['번호', '직원', '기간', '단위', '일수', '상태'], rows, links=links,
                     new=('휴가 신청', reverse('leave_new')) if me else None,
                     note=f'오늘 쓸 수 있는 내 연차: {lv.balance(me, timezone.localdate())}일' if me else '')


class LeaveForm(forms.Form):
    start = DateField('시작일')
    end = DateField('마지막 날')
    unit = forms.ChoiceField(choices=LeaveRequest._meta.get_field('unit').choices, label='단위')
    reason = forms.CharField(max_length=200, required=False, label='사유(적지 않아도 됩니다)')

    def clean(self):
        c = super().clean()
        if c.get('start') and c.get('end') and c['end'] < c['start']:
            raise forms.ValidationError('마지막 날이 시작일보다 앞입니다.')
        return c


@guarded()
def leave_new(request):
    me = _me(request)

    def do(c):
        r = lv.request_leave(me, c['start'], c['end'], c['unit'], c['reason'], request.user)
        ap.submit_auto('LV', r.pk, request.user)
        return 'leave_detail', r.pk
    return form_page(request, LeaveForm(request.POST or None), '휴가 신청', do, '신청하고 결재를 올렸습니다.')


@guarded()
def leave_detail(request, pk):
    r = get_object_or_404(_seen(request, LeaveRequest), pk=pk)
    acts = _resend(r, request, 'leave_submit')
    if r.status == 'APPROVED' and request.user.has_perm('hr.change_leaverequest'):
        acts.append(dict(label='승인된 휴가 취소', url=reverse('leave_cancel', args=[pk]), style='outline-danger'))
    return show_doc(request, f'휴가 {r.doc_no}', r.get_status_display(),
                    [('직원', r.employee.name), ('기간', f'{r.start_date} ~ {r.end_date}'), ('단위', r.get_unit_display()),
                     ('일수', r.days), ('사유', r.reason)],
                    [('어느 연차에서 썼나', ['생긴 날', '쓸 수 있는 마지막 날', '일수(취소는 음수)'],
                      [[str(u.grant.grant_date), str(u.grant.expire_date - dt.timedelta(1)), u.days]
                       for u in r.uses.select_related('grant').order_by('id')])], acts)


@require_POST
@guarded()
def leave_submit(request, pk):
    get_object_or_404(_seen(request, LeaveRequest), pk=pk)
    ap.submit_auto('LV', pk, request.user)
    messages.success(request, '결재를 올렸습니다.')
    return redirect('leave_detail', pk)


@require_POST
@guarded('hr.change_leaverequest')
def leave_cancel(request, pk):
    lv.cancel_leave(pk, request.user)
    messages.success(request, '취소하고 연차를 되돌렸습니다.')
    return redirect('leave_detail', pk)


@guarded('hr.view_leavegrant')
def leave_balance(request):
    now = timezone.localdate()
    rows = [[str(e), str(e.hire_date), lv.balance(e, now),
             e.leave_grants.filter(expire_date__gt=now, expire_date__lte=now + dt.timedelta(60))
             .annotate(left=F('days') - Sum('uses__days', default=0)).filter(left__gt=0).count()]
            for e in Employee.objects.exclude(retire_date__lt=now).order_by('emp_no')]
    acts = [dict(label='연차 만들기', url=reverse('leave_grant'), fields=[('day', '이날까지 생겨야 할 연차', 'date', today())])
            ] if request.user.has_perm('hr.add_leavegrant') else []
    return show_doc(request, '직원별 연차', facts=[('사람이 판정하기', ('입력하기', reverse('leave_judge')))] if acts else [], tables=[('', ['직원', '입사일', '남은 연차', '60일 안에 없어질 연차(건)'], rows)], actions=acts,
                    note='휴직이 있거나 출근율이 낮은 사람은 자동으로 만들지 않고 이름을 알려 줍니다. 그 기간은 사람이 판정해 넣습니다(안 생기면 0일).')


class JudgeForm(forms.Form):
    employee = Pick(Employee.objects.order_by('emp_no'), '직원')
    kind = forms.ChoiceField(choices=LeaveGrant._meta.get_field('kind').choices, label='구분')
    day = DateField('연차가 생기는 날(입사일에서 센 날)')
    days = forms.DecimalField(min_value=0, max_value=25, max_digits=4, decimal_places=1, label='일수(안 생기면 0)')
    note = forms.CharField(max_length=100, label='판정한 이유')


@guarded('hr.add_leavegrant')
def leave_judge(request):
    def do(c):
        lv.judge_grant(c['employee'], c['kind'], c['day'], c['days'], c['note'], request.user)
        return 'leave_balance'
    return form_page(request, JudgeForm(request.POST or None), '연차 사람이 판정하기', do)


@require_POST
@guarded('hr.add_leavegrant')
def leave_grant(request):
    """한 사람이 걸려도 나머지는 만든다(사람마다 따로 저장)."""
    day, made = post_day(request), 0
    if day > timezone.localdate():
        raise BusinessError('오늘까지만 만들 수 있습니다.')
    for e in Employee.objects.exclude(retire_date__lt=day).order_by('emp_no'):
        try:
            made += len(lv.grant_until(e, day))
        except BusinessError as err:
            messages.warning(request, f'{e.name}: {err}')
        for g, why in lv.stale_grants(e):
            messages.warning(request, f'{e.name}: {g.grant_date} 에 생긴 연차가 지금 근태와 맞지 않습니다({why}). 판정 입력으로 고치세요.')
    messages.success(request, f'연차 {made}건을 만들었습니다.')
    return redirect('leave_balance')
