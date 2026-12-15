"""2권 8장 화면: 구매 요청."""
import datetime as dt

from django import forms
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from approval import services as ap
from common.forms import LineFormSet, lines_of
from common.screens import DateField, post_day, post_int, show_doc, show_list, today
from common.services import BusinessError
from common.web import guarded, scoped
from masters.models import Partner

from . import request_services as rs
from .models import PurchaseRequest


def _mine(user):
    """구매 담당(발주 권한)은 승인된 요청을 모두 본다. 그 밖에는 데이터 범위대로."""
    own = scoped(PurchaseRequest.objects.all(), user)
    if user.has_perm('purchase.add_purchaseorder'):
        own = own | PurchaseRequest.objects.filter(status__in=['APPROVED', 'CLOSED'])
    return own.distinct()


@guarded('purchase.view_purchaserequest')
def request_list(request):
    rows = [[(r.doc_no, reverse('request_detail', args=[r.pk])), str(r.request_date), r.dept_name, r.est_total,
             r.get_status_display()] for r in _mine(request.user).order_by('-id')[:200]]
    return show_list(request, '구매 요청', ['번호', '요청일', '부서', '어림 금액', '상태'], rows,
                     new=('요청하기', reverse('request_new')) if request.user.has_perm('purchase.add_purchaserequest') else None)


class HeadForm(forms.Form):
    request_date = DateField('요청일', initial=dt.date.today)
    need_by = DateField('필요한 날', required=False)
    memo = forms.CharField(required=False, max_length=200, label='메모')


@guarded('purchase.add_purchaserequest')
def request_new(request):
    head, lines = HeadForm(request.POST or None), LineFormSet(request.POST or None)
    if request.method == 'POST' and head.is_valid() and lines.is_valid():
        c = head.cleaned_data
        try:
            r = rs.create_request(c['request_date'], [(i, q, p or 0) for i, q, p in lines_of(lines)], request.user,
                                  need_by=c['need_by'], memo=c['memo'])
            messages.success(request, f'{r.doc_no} 을(를) 만들었습니다. 결재를 올리세요.')
            return redirect('request_detail', r.pk)
        except BusinessError as e:
            head.add_error(None, str(e))
    return render(request, 'erp/order_new.html', dict(head=head, lines=lines, title='구매 요청'))


@guarded('purchase.view_purchaserequest')
def request_detail(request, pk):
    r = get_object_or_404(_mine(request.user), pk=pk)
    lines, acts = list(r.lines.select_related('item').order_by('line_no')), []
    if r.status in ('DRAFT', 'REJECTED') and r.created_by_id == request.user.pk:
        acts.append(dict(label='결재 올리기', url=reverse('request_submit', args=[r.pk])))
    if r.status == 'APPROVED' and request.user.has_perm('purchase.add_purchaseorder'):
        fields = [('partner', '매입처 코드', 'text', ''), ('day', '발주일', 'date', today())]
        for l in lines:
            if l.remaining:
                fields += [(f'qty_{l.pk}', f'{l.item_name} 수량', 'number', l.remaining),
                           (f'price_{l.pk}', '단가', 'number', l.est_price)]
        acts.append(dict(label='발주 만들기', url=reverse('request_convert', args=[r.pk]), fields=fields))
    return show_doc(
        request, f'구매 요청 {r.doc_no}', r.get_status_display(),
        [('요청한 사람', str(r.created_by)), ('부서', r.dept_name), ('요청일', str(r.request_date)),
         ('필요한 날', str(r.need_by or '')), ('어림 금액', r.est_total), ('메모', r.memo)],
        [('품목', ['품목', '수량', '어림 단가', '발주한 수량', '남은 수량'],
          [[l.item_name, l.qty, l.est_price, l.ordered_qty, l.remaining] for l in lines])], acts)


@require_POST
@guarded('purchase.add_purchaserequest')
def request_submit(request, pk):
    r = get_object_or_404(_mine(request.user), pk=pk)
    ap.submit_auto('PR', r.pk, request.user)
    messages.success(request, '결재를 올렸습니다.')
    return redirect('request_detail', pk)


@require_POST
@guarded('purchase.add_purchaseorder')
def request_convert(request, pk):
    r = get_object_or_404(_mine(request.user), pk=pk)
    partner = Partner.objects.filter(code=request.POST.get('partner', '').strip(), is_active=True,
                                     type__in=['BUY', 'BOTH']).first()
    if partner is None:
        raise BusinessError('매입처 코드를 정확히 넣으세요.')
    picks = []
    for l in r.lines.all():
        if request.POST.get(f'qty_{l.pk}'):
            q = post_int(request, f'qty_{l.pk}')
            price = post_int(request, f'price_{l.pk}')
            if price < 0:
                raise BusinessError('단가는 0보다 작을 수 없습니다.')
            if q:
                picks.append((l, q, price))
    with transaction.atomic():
        po = rs.convert_to_order(r.pk, partner, picks, request.user, post_day(request))
    messages.success(request, f'{po.doc_no} 발주를 만들었습니다.')
    return redirect('po_detail', po.pk) if scoped(type(po).objects.filter(pk=po.pk), request.user).exists() else redirect('request_detail', pk)
