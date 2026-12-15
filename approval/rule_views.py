"""2권 7장 화면: 결재선 규칙과 위임."""
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.backends.postgresql.psycopg_any import DateRange
from django.db.models import F
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.models import User
from common.screens import DateField, Pick, form_page, show_doc, show_list
from common.services import BusinessError, audit
from common.web import guarded

from . import services as ap
from .models import ApprovalLine, ApprovalRule, ApprovalRuleStep, Delegation
from .registry import KINDS


def _money(a, b):
    return f'{a:,}원 이상' + (f' {b:,}원 미만' if b is not None else '')


@guarded('approval.view_approvalrule')
def rule_list(request):
    rows = [[r.pk, (r.name, reverse('rule_detail', args=[r.pk])), KINDS[r.kind].name, _money(r.min_amount, r.max_amount),
             ' → '.join(str(s.user) if s.user else s.get_who_display() for s in r.steps.select_related('user')), r.is_active]
            for r in ApprovalRule.objects.order_by('-is_active', 'kind', 'min_amount')]
    return show_list(request, '결재선 규칙', ['번호', '이름', '문서', '금액', '결재 순서', '사용'], rows,
                     new=('새 규칙', reverse('rule_new')) if request.user.has_perm('approval.add_approvalrule') else None,
                     links=[('결재자 바꾸기', reverse('approver_change'))] if request.user.has_perm('approval.change_approvalline') else [])


class RuleForm(forms.Form):
    kind = forms.ChoiceField(label='문서')
    name = forms.CharField(max_length=50, label='이름')
    min_amount = forms.IntegerField(min_value=0, initial=0, label='금액(이상)')
    max_amount = forms.IntegerField(min_value=1, required=False, label='금액(미만, 비우면 끝없음)')

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields['kind'].choices = [(k.code, k.name) for k in KINDS.values()]
        for n in (1, 2, 3):
            self.fields[f'who{n}'] = forms.ChoiceField(
                choices=[('', '(없음)'), *ApprovalRuleStep._meta.get_field('who').choices], required=n == 1, label=f'{n}단계')
            self.fields[f'user{n}'] = Pick(User.objects.filter(is_active=True).order_by('username'),
                                           f'{n}단계에 지정한 사람', required=False)

    def clean(self):
        c = super().clean()
        if c.get('max_amount') and c['max_amount'] <= c.get('min_amount', 0):
            raise forms.ValidationError('금액 구간이 올바르지 않습니다.')
        steps = [(c.get(f'who{n}'), c.get(f'user{n}')) for n in (1, 2, 3)]
        while steps and not steps[-1][0]:
            if steps.pop()[1]:
                raise forms.ValidationError('지정한 사람이 있는 단계는 종류도 고르세요.')
        for who, u in steps:
            if not who or (who == 'USER') != (u is not None):
                raise forms.ValidationError('빈 단계가 중간에 있거나, 지정한 사람이 종류와 맞지 않습니다.')
        c['steps'] = steps
        return c


@guarded('approval.add_approvalrule')
def rule_new(request):
    def do(c):
        r = ap.add_rule(c['kind'], c['min_amount'], c['max_amount'], c['name'], c['steps'])
        audit(request.user, 'CREATE', r, after={'name': r.name})
        return 'rule_list'
    return form_page(request, RuleForm(request.POST or None), '새 결재선 규칙', do)


@guarded('approval.view_approvalrule')
def rule_detail(request, pk):
    r = get_object_or_404(ApprovalRule, pk=pk)
    act = []
    if r.is_active and request.user.has_perm('approval.change_approvalrule'):
        act = [dict(label='사용 중지', url=reverse('rule_stop', args=[r.pk]), style='danger')]
    return show_doc(request, r.name, '사용' if r.is_active else '중지',
                    [('문서', KINDS[r.kind].name), ('금액', _money(r.min_amount, r.max_amount))],
                    [('결재 순서', ['단계', '누가', '지정한 사람'],
                      [[s.step, s.get_who_display(), str(s.user or '')] for s in r.steps.all()])], act,
                    note='규칙을 바꾸려면 중지하고 새로 만듭니다. 이미 올린 문서의 결재선은 바뀌지 않습니다.')


@require_POST
@guarded('approval.change_approvalrule')
def rule_stop(request, pk):
    r = get_object_or_404(ApprovalRule, pk=pk)
    ApprovalRule.objects.filter(pk=pk).update(is_active=False)
    audit(request.user, 'STOP', r)
    messages.success(request, '중지했습니다.')
    return redirect('rule_list')


class DelegationForm(forms.Form):
    delegate = Pick(User.objects.filter(is_active=True).order_by('username'), '대신 결재할 사람')
    start = DateField('시작일')
    end = DateField('마지막 날')


@login_required
def delegation_list(request):
    """내 위임만 다룬다. 남의 결재 권한을 다른 사람에게 넘길 수 없다."""
    import datetime as dt
    rows = [[f'{d.owner} → {d.delegate}', str(d.period.lower), str(d.period.upper - dt.timedelta(1))]
            for d in (Delegation.objects.filter(owner=request.user) | Delegation.objects.filter(delegate=request.user))
            .select_related('owner', 'delegate').order_by('-period')]
    return show_list(request, '결재 위임', ['위임', '시작일', '마지막 날'], rows, new=('위임하기', reverse('delegation_new')))


@login_required
def delegation_new(request):
    import datetime as dt

    def do(c):
        if c['delegate'] == request.user:
            raise BusinessError('자기 자신에게는 위임할 수 없습니다.')
        if c['end'] < c['start']:
            raise BusinessError('마지막 날이 시작일보다 앞입니다.')
        d = Delegation.objects.create(owner=request.user, delegate=c['delegate'],
                                      period=DateRange(c['start'], c['end'] + dt.timedelta(1)))
        audit(request.user, 'DELEGATE', d, after={'delegate': c['delegate'].pk, 'start': str(c['start']), 'end': str(c['end'])})
        return 'delegation_list'
    return form_page(request, DelegationForm(request.POST or None), '결재 위임하기', do)


class ReplaceForm(forms.Form):
    """지금 차례인 결재자를 바꾼다(퇴사·긴 휴직으로 멈췄을 때)."""
    line = Pick(ApprovalLine.objects.none(), '결재와 지금 결재자')
    user = Pick(User.objects.filter(is_active=True).order_by('username'), '새 결재자')

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        f = self.fields['line']
        f.queryset = ApprovalLine.objects.filter(doc__status='IN_PROGRESS', status='WAITING', step=F('doc__current_step')
                                                 ).select_related('doc', 'approver').order_by('approver__is_active', 'doc_id')
        f.label_from_instance = lambda l: f'{l.doc.title} — {l.approver}' + ('' if l.approver.is_active else ' (사용 중지됨)')


@guarded('approval.change_approvalline')
def approver_change(request):
    def do(c):
        ap.replace_approver(c['line'].doc_id, c['line'].step, c['user'], request.user)
        return 'rule_list'
    return form_page(request, ReplaceForm(request.POST or None), '결재자 바꾸기', do, '결재자를 바꿨습니다.')
