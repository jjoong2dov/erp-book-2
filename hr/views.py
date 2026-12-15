"""2권 5장 화면: 직원·발령·휴직·퇴사·휴일 달력."""
import datetime as dt

from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.models import Department, User
from common.screens import DateField, Pick, form_page, post_day, show_doc, show_list, today
from common.services import BusinessError, audit
from common.web import guarded

from . import services as hs
from .models import Employee, Holiday, WorkSchedule


@guarded('hr.view_employee')
def employee_list(request):
    import datetime as dt
    now = dt.date.today()
    rows = []
    for e in Employee.objects.order_by('emp_no'):
        a = hs.assignment_on(e, e.retire_date if e.retire_date and e.retire_date < now else now)
        rows.append([(e.emp_no, reverse('employee_detail', args=[e.pk])), e.name, a.department.name if a else '',
                     str(e.hire_date), str(e.retire_date or ''), bool(e.user_id)])
    return show_list(request, '직원', ['사원번호', '이름', '부서', '입사일', '퇴사일', '로그인 계정'], rows,
                     new=('입사 등록', reverse('employee_new')) if request.user.has_perm('hr.add_employee') else None,
                     links=[('휴일 달력', reverse('holiday_list'))], note='주민등록번호는 저장하지 않습니다.')


class HireForm(forms.Form):
    emp_no = forms.CharField(max_length=20, label='사원번호')
    name = forms.CharField(max_length=50, label='이름')
    department = Pick(Department.objects.filter(is_active=True).order_by('code'), '부서')
    hire_date = DateField('입사일')
    schedule = Pick(WorkSchedule.objects.order_by('code'), '근무 형태')
    user = Pick(User.objects.filter(is_active=True, is_superuser=False, employee=None).order_by('username'), '로그인 계정(없으면 비움)', required=False)


@guarded('hr.add_employee')
def employee_new(request):
    def do(c):
        e = hs.hire(c['emp_no'], c['name'], c['department'], c['hire_date'], c['schedule'], request.user, user=c['user'])
        return 'employee_detail', e.pk
    return form_page(request, HireForm(request.POST or None), '입사 등록', do)


@guarded('hr.view_employee')
def employee_detail(request, pk):
    e = get_object_or_404(Employee.objects.select_related('schedule', 'user'), pk=pk)
    url = lambda n: reverse(n, args=[e.pk])
    acts, now = [], dt.date.today()
    state = '재직' if e.retire_date is None else '퇴사 예정' if e.retire_date >= now else '퇴사'
    if request.user.has_perm('hr.change_employee') and state != '퇴사':
        acts = [dict(label='퇴사 처리' if state == '재직' else '퇴사일 앞당기기', url=url('employee_retire'), style='danger',
                     fields=[('day', '마지막 근무일', 'date', today())])]
    return show_doc(
        request, str(e), state,
        facts=[('입사일', str(e.hire_date)), ('퇴사일', str(e.retire_date or '')), ('근무 형태', e.schedule.name),
               ('계정', e.user.username if e.user else '(없음)'),
               *([('발령·휴직', ('입력하기', url('employee_move')))] if acts else [])],
        tables=[('소속 이력', ['부서', '시작', '마지막 날'],
                 [[a.department.name, str(a.period.lower), _last(a.period)]
                  for a in e.assignments.select_related('department').order_by('period')]),
                ('휴직', ['사유', '시작', '마지막 날'],
                 [[a.reason, str(a.period.lower), _last(a.period)] for a in e.absences.order_by('period')])],
        actions=acts)


def _last(period):
    """[시작, 끝 다음 날) 로 저장한 기간을 사람이 읽는 마지막 날로."""
    return str(period.upper - dt.timedelta(1)) if period.upper else ''


class MoveForm(forms.Form):
    kind = forms.ChoiceField(choices=[('MOVE', '부서 발령'), ('ABSENCE', '휴직')], label='구분')
    department = Pick(Department.objects.filter(is_active=True).order_by('code'), '새 부서(발령일 때)', required=False)
    start = DateField('시작일')
    end = DateField('마지막 날(휴직일 때)', required=False)
    reason = forms.CharField(max_length=100, label='사유(휴직일 때)', required=False)

    def clean(self):
        c = super().clean()
        if c.get('kind') == 'MOVE' and not c.get('department'):
            raise forms.ValidationError('옮길 부서를 고르세요.')
        if c.get('kind') == 'ABSENCE' and not (c.get('end') and c.get('reason')):
            raise forms.ValidationError('휴직은 마지막 날과 사유를 넣으세요.')
        return c


@guarded('hr.change_employee')
def employee_move(request, pk):
    e = get_object_or_404(Employee, pk=pk)

    def do(c):
        if c['kind'] == 'MOVE':
            hs.transfer(e, c['department'], c['start'], request.user)
        else:
            hs.add_absence(e, c['start'], c['end'], c['reason'], request.user)
        return 'employee_detail', e.pk
    return form_page(request, MoveForm(request.POST or None), f'{e} 발령·휴직', do)


@require_POST
@guarded('hr.change_employee')
def employee_retire(request, pk):
    e = get_object_or_404(Employee, pk=pk)
    stuck = hs.retire_employee(e, post_day(request), request.user)
    messages.success(request, '퇴사 처리했습니다.')
    if stuck:
        messages.warning(request, f'이 사람의 차례에서 멈춘 결재가 {len(stuck)}건 있습니다. 결재자를 바꾸세요: '
                         + ', '.join(d.title for d in stuck))
    return redirect('employee_detail', pk)


class HolidayForm(forms.Form):
    day = DateField('날짜')
    name = forms.CharField(max_length=50, label='이름')
    kind = forms.ChoiceField(choices=Holiday._meta.get_field('kind').choices, label='구분')


@guarded('hr.view_holiday')
def holiday_list(request):
    return show_list(request, '휴일 달력', ['날짜', '이름', '구분'],
                     [[str(h.day), h.name, h.get_kind_display()] for h in Holiday.objects.order_by('-day')[:200]],
                     new=('휴일 넣기', reverse('holiday_new')) if request.user.has_perm('hr.add_holiday') else None,
                     note='공휴일은 해마다 정부 발표를 보고 넣습니다.')


@guarded('hr.add_holiday')
def holiday_new(request):
    def do(c):
        from finance.services import ensure_period_open
        ensure_period_open(c['day'], 'ATTEND')
        if Holiday.objects.filter(day=c['day']).exists():
            raise BusinessError('이미 등록한 날짜입니다.')
        audit(request.user, 'CREATE', Holiday.objects.create(**c), after={'day': str(c['day']), 'name': c['name']})
        return 'holiday_list'
    return form_page(request, HolidayForm(request.POST or None), '휴일 넣기', do)
