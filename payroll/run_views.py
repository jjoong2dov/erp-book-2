"""2권 16장 화면: 급여 계산 초안과 고정 급여·규칙. 공제와 확정은 17장에서 붙인다. 급여 담당 권한이 있는 사람만 본다."""
import datetime as dt

from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from common.screens import DateField, Pick, form_page, show_doc, show_list
from common.services import BusinessError, audit
from common.web import guarded
from hr.models import Employee

from . import services as ps
from .models import EmployeePay, PayItem, PayrollRun, PayRule


class MonthField(forms.CharField):
    """<input type=month> 의 2027-04 를 202704 로."""
    def __init__(self, label):
        super().__init__(label=label, widget=forms.TextInput(attrs={'type': 'month'}))

    def clean(self, v):
        try:
            return dt.datetime.strptime(super().clean(v), '%Y-%m').strftime('%Y%m')
        except ValueError:
            raise forms.ValidationError('달을 고르세요.')


def _run_name(r):
    return f'{r.yyyymm[:4]}-{r.yyyymm[4:]} {r.get_kind_display()}'


def _people(run):
    return Employee.objects.filter(pk__in=run.lines.values('employee')).order_by('emp_no')


@guarded('payroll.view_payrollrun')
def payroll_list(request):
    can = request.user.has_perm
    rows = [[(_run_name(r), reverse('payroll_detail', args=[r.pk])), str(r.pay_date), r.lines.values('employee').distinct().count(),
             sum(ps.gross(r, e) for e in _people(r)), r.get_status_display()]
            for r in PayrollRun.objects.order_by('-yyyymm', '-id')[:60]]
    links = [('고정 급여', reverse('pay_list')), ('요율·규칙', reverse('payrule_list'))]
    return show_list(request, '급여', ['급여', '지급일', '사람', '지급액 합계', '상태'], rows, links=links,
                     new=('급여 계산', reverse('payroll_new')) if can('payroll.add_payrollrun') else None,
                     note='근태 마감을 한 뒤에 계산합니다.')


class RunForm(forms.Form):
    yyyymm = MonthField('일한 달')
    pay_date = DateField('지급일')


@guarded('payroll.add_payrollrun')
def payroll_new(request):
    def do(c):
        return 'payroll_detail', ps.run_payroll(c['yyyymm'], c['pay_date'], request.user).pk
    return form_page(request, RunForm(request.POST or None), '급여 계산', do, '계산했습니다. 확정 전에 사람마다 확인하세요.')


@guarded('payroll.view_payrollrun')
def payroll_detail(request, pk):
    r = get_object_or_404(PayrollRun, pk=pk)
    rows = [[(str(e), reverse('payroll_person', args=[pk, e.pk])), ps.gross(r, e)] for e in _people(r)]
    acts = [dict(label='다시 계산', url=reverse('payroll_act', args=[pk, 'recompute']), style='outline-primary')
            ] if request.user.has_perm('payroll.change_payrollrun') and r.status == 'DRAFT' else []
    return show_doc(request, f'급여 {_run_name(r)}', r.get_status_display(), [('지급일', str(r.pay_date))],
                    [('', ['직원', '지급'], rows)], acts)


@require_POST
@guarded('payroll.change_payrollrun')
def payroll_act(request, pk, action):
    r = get_object_or_404(PayrollRun, pk=pk)
    if action != 'recompute':
        raise BusinessError('없는 동작입니다.')
    ps.run_payroll(r.yyyymm, r.pay_date, request.user)
    messages.success(request, '다시 계산했습니다.')
    return redirect('payroll_detail', pk)


@guarded('payroll.view_payrollrun')
def payroll_person(request, pk, emp):
    r, e = get_object_or_404(PayrollRun, pk=pk), get_object_or_404(Employee, pk=emp)
    lines = r.lines.filter(employee=e).select_related('item').order_by('item__sort')
    return show_doc(request, f'{e.name} {_run_name(r)} 급여', r.get_status_display(),
                    [('지급 합계', ps.gross(r, e)), ('급여', ('돌아가기', reverse('payroll_detail', args=[pk])))],
                    [('지급', ['항목', '금액', '계산 근거'], [[l.item.name, l.amount, l.basis] for l in lines])])


# ---- 기준값: 고정 급여, 규칙 ----

def _span(p):
    return f'{p.lower} ~ {p.upper - dt.timedelta(1) if p.upper else ""}'


@guarded('payroll.view_employeepay')
def pay_list(request):
    return show_doc(
        request, '고정 급여',
        facts=([('고정 급여', ('바꾸기', reverse('pay_set')))] if request.user.has_perm('payroll.add_employeepay') else []),
        tables=[('고정 급여', ['직원', '항목', '금액', '적용 기간'],
                 [[p.employee.name, p.item.name, p.amount, _span(p.period)] for p in EmployeePay.objects.exclude(period__isempty=True)
                  .select_related('employee', 'item').order_by('employee__emp_no', 'item__sort', '-period')])],
        note='이전 값은 지우지 않고 기간을 닫습니다.')


class PayForm(forms.Form):
    employee = Pick(Employee.objects.order_by('emp_no'), '직원')
    item = Pick(PayItem.objects.filter(kind='EARN').exclude(code__in=['OT_PAY', 'NIGHT_PAY', 'HOL_PAY', 'HOL_PAY8', 'ABSENT_DED', 'EXTRA']), '항목')
    amount = forms.IntegerField(min_value=0, label='월 금액')
    start = DateField('적용 시작일')

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields['item'].label_from_instance = lambda i: i.name


@guarded('payroll.add_employeepay')
def pay_set(request):
    def do(c):
        p = ps.set_pay(c['employee'], c['item'].code, c['amount'], c['start'])
        audit(request.user, 'PAY_SET', p, after={'employee': c['employee'].emp_no, 'item': c['item'].code, 'amount': c['amount'],
                                                 'start': str(c['start'])})
        return 'pay_list'
    return form_page(request, PayForm(request.POST or None), '고정 급여 바꾸기', do)


@guarded('payroll.view_payrule')
def payrule_list(request):
    rows = [[r.key, f'{r.value.normalize():f}', _span(r.period), r.source, str(r.checked_on)] for r in PayRule.objects.order_by('key', '-period')]
    return show_list(request, '요율·규칙', ['이름', '값', '적용 기간', '근거', '확인한 날'], rows,
                     new=('새 값 넣기', reverse('payrule_new')) if request.user.has_perm('payroll.add_payrule') else None,
                     note='요율이 바뀌면 새 값을 시작일과 함께 넣습니다. 값이 없는 달의 급여는 계산되지 않습니다.')


class RuleForm(forms.Form):
    key = forms.CharField(max_length=30, label='이름(목록과 똑같이, 부록 D)')
    value = forms.DecimalField(max_digits=14, decimal_places=6, min_value=0, label='값(요율 4.75%는 0.0475)')
    start = DateField('적용 시작일')
    end = DateField('적용 마지막 날(정해졌을 때만)', required=False)
    source = forms.CharField(max_length=200, label='근거(법 조문·고시·통지)')


@guarded('payroll.add_payrule')
def payrule_new(request):
    def do(c):
        if c['end'] and c['end'] < c['start']:
            raise BusinessError('마지막 날이 시작일보다 앞입니다.')
        r = ps.set_rule(c['key'], c['value'], c['start'], c['source'], dt.date.today(),
                        end=c['end'] + dt.timedelta(1) if c['end'] else None)
        audit(request.user, 'RULE_SET', r, after={'key': c['key'], 'value': str(c['value']), 'start': str(c['start']),
                                              'end': str(c['end'] or '')})
        return 'payrule_list'
    return form_page(request, RuleForm(request.POST or None), '요율·규칙 새 값', do)
