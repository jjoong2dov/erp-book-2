import datetime as dt

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from accounts.models import User
from approval import services as ap
from common.forms import LineFormSet, OrderHeadForm, lines_of, new_request_key
from common.web import guarded, scoped
from masters.models import Warehouse

from . import services as ps
from .models import PurchaseOrder, Receipt


@guarded('purchase.view_purchaseorder')
def po_list(request):
    rows = scoped(PurchaseOrder.objects.all(), request.user).order_by('-order_date', '-id')
    st = request.GET.get('status')
    if st:
        rows = rows.filter(status=st)
    return render(request, 'erp/order_list.html', dict(rows=rows[:200], title='발주', detail='po_detail',
                  new='po_new', statuses=PurchaseOrder.STATUSES, st=st))


@guarded('purchase.add_purchaseorder')
def po_new(request):
    head = OrderHeadForm(request.POST or None, partner_types=('BUY', 'BOTH'))
    lines = LineFormSet(request.POST or None)
    if request.method == 'POST' and head.is_valid() and lines.is_valid():
        po = ps.create_order(head.cleaned_data['partner'], head.cleaned_data['order_date'],
                             lines_of(lines), request.user, head.cleaned_data['memo'])
        messages.success(request, f'{po.doc_no} 발주를 만들었습니다.')
        return redirect('po_detail', po.pk)
    return render(request, 'erp/order_new.html', dict(head=head, lines=lines, title='발주 작성'))


@guarded('purchase.view_purchaseorder')
def po_detail(request, pk):
    po = get_object_or_404(scoped(PurchaseOrder.objects.all(), request.user), pk=pk)
    approvers = User.objects.filter(is_active=True).exclude(pk=request.user.pk).order_by('username')
    return render(request, 'erp/po_detail.html', dict(
        po=po, lines=po.lines.order_by('line_no'), receipts=po.receipts.order_by('id'),
        approvals=po.approvals.order_by('id'), approvers=approvers, by_rule=ap.has_rules('PO'),
        warehouses=Warehouse.objects.all(), today=dt.date.today(), rkey=new_request_key()))


@guarded('purchase.change_purchaseorder')
def po_submit(request, pk):
    get_object_or_404(scoped(PurchaseOrder.objects.all(), request.user), pk=pk)   # 내 범위의 발주만
    if request.method == 'POST':
        comment = request.POST.get('comment', '')
        if ap.has_rules('PO'):          # 2권 7장: 규칙이 있으면 결재선을 고를 수 없다
            ap.submit_auto('PO', pk, request.user, comment=comment)
        else:
            ids = [i for i in request.POST.getlist('approver') if i]
            ap.submit(pk, [User.objects.get(pk=i) for i in ids], request.user, comment)
        messages.success(request, '결재를 올렸습니다.')
    return redirect('po_detail', pk)


@guarded('purchase.change_purchaseorder')
def po_cancel(request, pk):
    """2권 8장: 작성·반려 상태의 발주 취소. 구매 요청에서 온 발주면 요청 수량이 되돌아간다."""
    get_object_or_404(scoped(PurchaseOrder.objects.all(), request.user), pk=pk)
    if request.method == 'POST':
        ps.cancel_order(pk, request.user)
        messages.success(request, '발주를 취소했습니다.')
    return redirect('po_detail', pk)


@guarded('purchase.add_receipt')
def receipt_new(request, pk):
    po = get_object_or_404(scoped(PurchaseOrder.objects.all(), request.user), pk=pk)
    if request.method == 'POST':
        lines = []
        for ol in po.lines.all():
            q = int(request.POST.get(f'qty_{ol.pk}') or 0)
            if q > 0:
                lines.append((ol, q))
        if not lines:
            messages.error(request, '입고 수량을 넣으세요.')
            return redirect('po_detail', pk)
        day = dt.date.fromisoformat(request.POST['day'])
        wh = Warehouse.objects.get(pk=request.POST['warehouse'])
        r = ps.create_receipt(po.pk, wh, day, lines, request.user)
        messages.success(request, f'{r.doc_no} 입고를 작성했습니다. 확정해야 재고가 늘어납니다.')
    return redirect('po_detail', pk)


@guarded('purchase.change_receipt')
def receipt_confirm(request, pk):
    # 입고도 발주의 데이터 범위를 따른다(볼 수 없는 발주의 입고는 404)
    r = get_object_or_404(Receipt, pk=pk, order__in=scoped(PurchaseOrder.objects.all(), request.user))
    if request.method == 'POST':
        ps.confirm_receipt(r.pk, request.user, request.POST.get('rkey'))
        messages.success(request, f'{r.doc_no} 입고를 확정했습니다.')
    return redirect('po_detail', r.order_id)
