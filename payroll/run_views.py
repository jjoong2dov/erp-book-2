"""2권 16·17장 화면: 급여 계산·조정·확정·정정·지급과 기준값. 급여 담당 권한이 있는 사람만 본다."""
import datetime as dt

from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from common.screens import DateField, Pick, form_page, post_day, post_int, show_doc, show_list, today
from common.services import BusinessError, audit
from common.web import guarded
from hr.models import Employee

from . import confirm as cf, deduct as dd, services as ps
from .models import EmployeePay, PayAdjustment, PayItem, PayProfile, PayrollRun, PayRule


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


@guarded('payroll.view_payrollrun')
def payroll_list(request):
    can = request.user.has_perm
    rows = [[(_run_name(r), reverse('payroll_detail', args=[r.pk])), str(r.pay_date), r.lines.values('employee').distinct().count(),
             sum(ps.net(r, e) for e in cf._people(r)), r.get_status_display()]
            for r in PayrollRun.objects.order_by('-yyyymm', '-id')[:60]]
    links = [('고정 급여', reverse('pay_list')), ('조정', reverse('adjust_list')), ('요율·규칙', reverse('payrule_list'))]
    return show_list(request, '급여', ['급여', '지급일', '사람', '차인 지급액 합계', '상태'], rows, links=links,
                     new=('급여 계산', reverse('payroll_new')) if can('payroll.add_payrollrun') else None,
                     note='근태 마감 → 급여 계산 → 확인·조정 → 확정 → 이체 기록 → 급여 마감 순서입니다.')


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
    r = get_object_or_404(PayrollRun.objects.select_related('corrects'), pk=pk)
    runs = cf._family(r)
    rows, left = [], []
    for e in cf._people(r):
        due, paid = cf._due_paid(runs, e)
        rows.append([(str(e), reverse('payroll_person', args=[pk, e.pk])), ps.gross(r, e), ps.total(r, e, 'DEDUCT'), ps.net(r, e),
                     ps.total(r, e, 'FIRM'), due - paid if r.status == 'CONFIRMED' else ''])
        if due != paid:
            left.append((f'amt_{e.pk}', e.name, 'number', due - paid))
    acts = []
    act = lambda name, label, **kw: acts.append(dict(label=label, url=reverse('payroll_act', args=[pk, name]), **kw))
    if request.user.has_perm('payroll.change_payrollrun'):
        if r.status == 'DRAFT':
            if r.kind == 'REGULAR':
                act('recompute', '다시 계산', style='outline-primary')
            else:
                act('drop', '정정 버리기', style='outline-danger')
            act('confirm', '확정', fields=[('seen', '', 'hidden', cf.stamp(r))])
        else:
            if left:
                act('payout', '이체 결과 기록', fields=[('day', '이체일', 'date', str(r.pay_date)), *left])
            if r.kind == 'REGULAR':
                act('correct', '정정 급여 만들기', style='outline-danger',
                    fields=[('day', '정정분 지급일', 'date', max(today(), str(r.pay_date))), ('reason', '이유', 'text', '')])
    facts = [('지급일', str(r.pay_date))]
    if r.corrects:
        facts.append(('원래 급여', (_run_name(r.corrects), reverse('payroll_detail', args=[r.corrects_id]))))
    facts += [('정정', (f'{c.pay_date} {c.get_status_display()}', reverse('payroll_detail', args=[c.pk]))) for c in r.corrections.order_by('id')]
    return show_doc(request, f'급여 {_run_name(r)}', r.get_status_display(), facts,
                    [('', ['직원', '지급', '공제', '차인 지급액', '회사 부담 보험료', '아직 안 준 금액(정정 포함)'], rows)], acts,
                    note='확정한 급여는 고칠 수 없습니다. 남은 금액이 음수면 돌려받을 돈입니다.')


@require_POST
@guarded('payroll.change_payrollrun')
def payroll_act(request, pk, action):
    r, done = get_object_or_404(PayrollRun, pk=pk), '처리했습니다.'
    if action == 'recompute':
        ps.run_payroll(r.yyyymm, r.pay_date, request.user)
        done = '다시 계산했습니다.'
    elif action == 'confirm':
        cf.confirm_payroll(pk, request.user, seen=request.POST.get('seen', ''))
        done = '확정하고 임금명세서를 냈습니다.'
    elif action == 'correct':
        pk = cf.make_correction(pk, post_day(request), request.POST.get('reason', '').strip(), request.user).pk
        done = '차이만 담은 정정 급여를 만들었습니다. 확인하고 확정하세요.'
    elif action == 'drop':
        cf.drop_correction(pk, request.user)
        pk = r.corrects_id
    elif action == 'payout':
        amounts = {e: post_int(request, f'amt_{e.pk}') for e in cf._people(r) if request.POST.get(f'amt_{e.pk}')}
        amounts = {e: a for e, a in amounts.items() if a}
        if not amounts:
            raise BusinessError('이체한 금액을 넣으세요.')
        cf.record_payouts(pk, post_day(request), amounts, request.user)
        done = '이체 결과를 기록했습니다.'
    else:
        raise BusinessError('없는 동작입니다.')
    messages.success(request, done)
    return redirect('payroll_detail', pk)


@guarded('payroll.view_payrollrun')
def payroll_person(request, pk, emp):
    r, e = get_object_or_404(PayrollRun, pk=pk), get_object_or_404(Employee, pk=emp)
    lines = r.lines.filter(employee=e).select_related('item').order_by('item__sort')
    return show_doc(request, f'{e.name} {_run_name(r)} 급여', r.get_status_display(),
                    [('차인 지급액', ps.net(r, e)), ('급여', ('돌아가기', reverse('payroll_detail', args=[pk])))],
                    [(name, ['항목', '금액', '계산 근거'], [[l.item.name, l.amount, l.basis] for l in lines if l.item.kind == k])
                     for k, name in PayItem._meta.get_field('kind').choices])


# ---- 기준값: 고정 급여, 공제 기준, 조정, 요율 ----

def _span(p):
    return f'{p.lower} ~ {p.upper - dt.timedelta(1) if p.upper else ""}'


@guarded('payroll.view_employeepay')
def pay_list(request):
    can = request.user.has_perm
    profs = [[p.employee.name, _span(p.period), p.nps_base, p.health_base, p.emp_insured, p.family, p.children, f'{p.tax_percent}%']
             for p in PayProfile.objects.select_related('employee').order_by('employee__emp_no', '-period')]
    return show_doc(
        request, '고정 급여와 공제 기준',
        facts=([('고정 급여', ('바꾸기', reverse('pay_set')))] if can('payroll.add_employeepay') else [])
        + ([('공제 기준', ('바꾸기', reverse('profile_set')))] if can('payroll.add_payprofile') else []),
        tables=[('고정 급여', ['직원', '항목', '금액', '적용 기간'],
                 [[p.employee.name, p.item.name, p.amount, _span(p.period)] for p in EmployeePay.objects.exclude(period__isempty=True)
                  .select_related('employee', 'item').order_by('employee__emp_no', 'item__sort', '-period')]),
                ('공제 기준', ['직원', '적용 기간', '국민연금 기준소득월액', '건강보험 보수월액', '고용보험', '가족 수', '자녀 수', '원천징수'], profs)],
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


class ProfileForm(forms.Form):
    employee = Pick(Employee.objects.order_by('emp_no'), '직원')
    start = DateField('적용 시작일')
    nps_base = forms.IntegerField(min_value=0, label='국민연금 기준소득월액(공단 통지, 0이면 대상 아님)')
    health_base = forms.IntegerField(min_value=0, label='건강보험 보수월액(공단 통지, 0이면 대상 아님)')
    emp_insured = forms.BooleanField(required=False, initial=True, label='고용보험 대상')
    family = forms.IntegerField(min_value=1, max_value=20, initial=1, label='공제 대상 가족 수(본인 포함)')
    children = forms.IntegerField(min_value=0, max_value=19, initial=0, label='그중 8~20세 자녀 수')
    tax_percent = forms.TypedChoiceField(coerce=int, choices=[(80, '80%'), (100, '100%'), (120, '120%')], initial=100, label='원천징수 비율')

    def clean(self):
        c = super().clean()
        if c.get('children', 0) >= c.get('family', 1):
            raise forms.ValidationError('자녀 수는 본인을 뺀 가족 수를 넘을 수 없습니다.')
        return c


@guarded('payroll.add_payprofile')
def profile_set(request):
    def do(c):
        v = {k: c[k] for k in ('nps_base', 'health_base', 'emp_insured', 'family', 'children', 'tax_percent')}
        p = dd.set_profile(c['employee'], c['start'], **v)
        audit(request.user, 'PROFILE_SET', p, after={'employee': c['employee'].emp_no, 'start': str(c['start']), **v})
        return 'pay_list'
    return form_page(request, ProfileForm(request.POST or None), '공제 기준 바꾸기', do)


@guarded('payroll.view_payadjustment')
def adjust_list(request):
    rows = [[f'{a.yyyymm[:4]}-{a.yyyymm[4:]}', a.employee.name, a.item.name, a.get_mode_display(), a.amount, a.reason]
            for a in PayAdjustment.objects.select_related('employee', 'item').order_by('-yyyymm', 'employee__emp_no')[:200]]
    return show_list(request, '급여 조정', ['달', '직원', '항목', '방식', '금액', '이유'], rows,
                     new=('조정 넣기', reverse('pay_adjust')) if request.user.has_perm('payroll.add_payadjustment') else None,
                     note='공단 고지액은 "대신", 연말정산·격려금은 "더하기"로 넣습니다. 넣은 뒤 급여를 다시 계산하세요.')


class AdjustForm(forms.Form):
    employee = Pick(Employee.objects.order_by('emp_no'), '직원')
    yyyymm = MonthField('일한 달')
    item = Pick(PayItem.objects.filter(ordinary=False), '항목')
    mode = forms.ChoiceField(choices=PayAdjustment._meta.get_field('mode').choices, label='방식')
    amount = forms.IntegerField(label='금액(환급은 음수)')
    reason = forms.CharField(max_length=100, label='이유')

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields['item'].label_from_instance = lambda i: f'{i.get_kind_display()} {i.name}'


@guarded('payroll.add_payadjustment')
def pay_adjust(request):
    def do(c):
        dd.adjust(c['employee'], c['yyyymm'], c['item'].code, c['mode'], c['amount'], c['reason'], request.user)
        return 'adjust_list'
    return form_page(request, AdjustForm(request.POST or None), '급여 조정 넣기', do)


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
