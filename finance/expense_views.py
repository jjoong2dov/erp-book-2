"""2권 8·10장 화면: 지출 결의, 배분 취소·환급."""
import datetime as dt

from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounting.models import Account
from approval import services as ap
from common.screens import DateField, Pick, form_page, post_day, post_int, show_doc, show_list, today
from common.web import guarded, scoped
from masters.models import Partner

from . import services as fs
from .models import Expense, Payment, PaymentAllocation


def _mine(user):
    """재무(지급 권한)는 전부, 그 밖에는 데이터 범위대로."""
    return Expense.objects.all() if user.has_perm('finance.add_payment') else scoped(Expense.objects.all(), user)


@guarded('finance.view_expense')
def expense_list(request):
    rows = [[(e.doc_no, reverse('expense_detail', args=[e.pk])), str(e.expense_date), e.title, e.payee.name, e.amount,
             e.get_status_display()] for e in _mine(request.user).select_related('payee').order_by('-id')[:200]]
    return show_list(request, '지출 결의', ['번호', '일자', '내용', '받는 곳', '금액', '상태'], rows,
                     new=('지출 올리기', reverse('expense_new')) if request.user.has_perm('finance.add_expense') else None)


class ExpenseForm(forms.Form):
    day = DateField('일자', initial=dt.date.today)
    payee = Pick(Partner.objects.filter(is_active=True).order_by('code'), '받는 곳')
    title = forms.CharField(max_length=100, label='내용')
    amount = forms.IntegerField(min_value=1, label='금액(원)')
    account = Pick(Account.objects.filter(is_active=True, type='EXP', code__startswith='8').exclude(code='801').order_by('code'),
                   '비용 종류')


@guarded('finance.add_expense')
def expense_new(request):
    def do(c):
        e = fs.create_expense(c['day'], c['payee'], c['title'], c['amount'], request.user, account_code=c['account'].code)
        return 'expense_detail', e.pk
    return form_page(request, ExpenseForm(request.POST or None), '지출 결의', do, '만들었습니다. 결재를 올리세요.')


@guarded('finance.view_expense')
def expense_detail(request, pk):
    e = get_object_or_404(_mine(request.user).select_related('payee', 'payment'), pk=pk)
    acts = []
    if e.status in ('DRAFT', 'REJECTED') and e.created_by_id == request.user.pk:
        acts.append(dict(label='결재 올리기', url=reverse('expense_submit', args=[pk])))
    if e.status == 'APPROVED' and request.user.has_perm('finance.add_payment'):
        acts.append(dict(label='지급', url=reverse('expense_pay', args=[pk]), fields=[('day', '지급일', 'date', today())]))
    return show_doc(request, f'지출 결의 {e.doc_no}', e.get_status_display(),
                    [('올린 사람', str(e.created_by)), ('일자', str(e.expense_date)), ('받는 곳', e.payee.name),
                     ('내용', e.title), ('금액', e.amount), ('비용 계정', e.account_code),
                     ('지급', e.payment.doc_no if e.payment else '')], actions=acts)


@require_POST
@guarded('finance.add_expense')
def expense_submit(request, pk):
    get_object_or_404(_mine(request.user), pk=pk)
    ap.submit_auto('EX', pk, request.user)
    messages.success(request, '결재를 올렸습니다.')
    return redirect('expense_detail', pk)


@require_POST
@guarded('finance.add_payment')
def expense_pay(request, pk):
    fs.pay_expense(pk, post_day(request), request.user)
    messages.success(request, '지급했습니다.')
    return redirect('expense_detail', pk)


@require_POST
@guarded('finance.add_paymentallocation')
def alloc_undo(request, pk):
    a = get_object_or_404(PaymentAllocation, pk=pk)
    fs.unallocate(a.pk, post_day(request), request.user)
    messages.success(request, '배분을 취소했습니다. 다시 맞추거나 환급하세요.')
    return redirect('payment_detail', a.payment_id)


@require_POST
@guarded('finance.add_payment')
def payment_refund(request, pk):
    get_object_or_404(Payment, pk=pk)
    r = fs.refund(pk, post_int(request, 'amount'), post_day(request), request.user)
    messages.success(request, f'{r.doc_no} 환급을 기록했습니다.')
    return redirect('payment_detail', pk)
