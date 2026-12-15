"""2권 14장 화면: 근태, 초과 근무."""
import datetime as dt

from django import forms
from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from approval import services as ap
from common.screens import DateField, Pick, form_page, month_of, show_doc, show_list
from common.services import BusinessError
from common.web import guarded

from . import attendance as at
from .models import DailyAttendance, Employee, OvertimeRequest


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
    return Employee.objects.filter(hire_date__lt=(first + dt.timedelta(32)).replace(day=1)).exclude(retire_date__lt=first).order_by('emp_no')


@guarded('hr.view_dailyattendance')
def attendance_month(request):
    ym = month_of(request)
    rows = []
    for e in _staff(ym):
        s = at.month_summary(e, ym)
        rows.append([(str(e), reverse('attendance_person', args=[e.pk]) + f'?m={ym[:4]}-{ym[4:]}'), s['days'],
                     *(_hours(s[k]) for k in ('regular', 'short', 'overtime', 'night', 'holiday', 'holiday_over8'))])
    acts = [dict(label='이달 근태 계산', url=reverse('attendance_compute'), fields=[('m', '달', 'month', f'{ym[:4]}-{ym[4:]}')])
            ] if request.user.has_perm('hr.change_dailyattendance') else []
    return show_doc(request, '근태', tables=[('', ['직원', '계산한 날', '소정', '모자람', '연장', '야간', '휴일', '휴일 8시간 넘음'], rows)],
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
             *(_hours(getattr(d, k)) for k in ('regular', 'short', 'overtime', 'night')), _hours(d.holiday + d.holiday_over8)]
            for d in DailyAttendance.objects.filter(employee=e, work_date__year=ym[:4], work_date__month=ym[4:]).order_by('work_date')]
    return show_list(request, f'{e.name} 근태', ['날짜', '구분', '출근', '퇴근', '소정', '모자람', '연장', '야간', '휴일'], rows, month=ym,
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


# ---- 초과 근무: 본인이 신청하고, 담당자는 모두 본다 ----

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
