"""13장 화면: 반품·재고 조정·실사."""
import datetime as dt

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render

from common.models import CommonCode
from common.services import BusinessError
from common.web import guarded, scoped
from masters.models import Item, Warehouse
from purchase.models import PurchaseOrder, Receipt
from sales.models import SalesOrder, Shipment

from . import doc_services as ds
from .models import ReturnDoc, StockAdjustment, StockCount


@guarded('inventory.view_returndoc')
def return_list(request):
    return render(request, 'erp/return_list.html', dict(
        rows=ReturnDoc.objects.select_related('partner').order_by('-id')[:200]))


@guarded('inventory.add_returndoc')
def return_from_shipment(request, pk):
    """출고 화면에서 '반품' → 원출고 줄마다 반품 수량 입력."""
    s = get_object_or_404(Shipment, pk=pk, status='CONFIRMED',
                          order__in=scoped(SalesOrder.objects.all(), request.user))
    return _return_form(request, s.lines.select_related('order_line'), s.order.partner, s.warehouse,
                        lambda lines, day, reason: ds.create_sales_return(
                            s.order.partner, s.warehouse, day, lines, reason, request.user),
                        f'판매 반품 — {s.doc_no}', 'order_line.item_name')


@guarded('inventory.add_returndoc')
def return_from_receipt(request, pk):
    r = get_object_or_404(Receipt, pk=pk, status='CONFIRMED',
                          order__in=scoped(PurchaseOrder.objects.all(), request.user))
    return _return_form(request, r.lines.select_related('order_line'), r.order.partner, r.warehouse,
                        lambda lines, day, reason: ds.create_purchase_return(
                            r.order.partner, r.warehouse, day, lines, reason, request.user),
                        f'구매 반품 — {r.doc_no}', 'order_line.item_name')


def _return_form(request, src_lines, partner, wh, create, title, _unused):
    src_lines = list(src_lines)
    if request.method == 'POST':
        lines = [(l, int(request.POST.get(f'qty_{l.pk}') or 0)) for l in src_lines]
        lines = [(l, q) for l, q in lines if q > 0]
        reason = request.POST.get('reason', '').strip()
        if not lines or not reason:
            messages.error(request, '반품 수량과 사유를 넣으세요.')
        else:
            d = create(lines, dt.date.fromisoformat(request.POST['day']), reason)
            ds.confirm_return(d.pk, request.user)
            messages.success(request, f'{d.doc_no} 반품을 확정했습니다.')
            return redirect('return_list')
    return render(request, 'erp/return_form.html', dict(title=title, lines=src_lines, partner=partner,
                  today=dt.date.today()))


@guarded('inventory.add_stockadjustment')
def adjust_new(request):
    items = Item.objects.filter(is_active=True).order_by('code')
    reasons = CommonCode.objects.filter(group__code='ADJ_REASON', is_active=True).exclude(code='COUNT')
    if request.method == 'POST':
        item = get_object_or_404(Item, pk=request.POST['item'])
        qty = int(request.POST.get('qty') or 0)
        cost = request.POST.get('unit_cost') or None
        if qty == 0:
            messages.error(request, '조정 수량을 넣으세요(늘리면 +, 줄이면 -).')
        else:
            a = ds.adjust(Warehouse.objects.get(pk=request.POST['warehouse']),
                          dt.date.fromisoformat(request.POST['day']), request.POST['reason'],
                          [(item, qty, int(cost) if cost else None)], request.user, request.POST.get('memo', ''))
            messages.success(request, f'{a.doc_no} 재고 조정을 반영했습니다.')
            return redirect('stock_list')
    return render(request, 'erp/adjust_form.html', dict(items=items, reasons=reasons,
                  warehouses=Warehouse.objects.all(), today=dt.date.today()))


@guarded('inventory.view_stockcount')
def count_list(request):
    return render(request, 'erp/count_list.html', dict(rows=StockCount.objects.order_by('-id')[:100],
                  warehouses=Warehouse.objects.all(), today=dt.date.today()))


@guarded('inventory.add_stockcount')
def count_open(request):
    if request.method == 'POST':
        c = ds.open_count(Warehouse.objects.get(pk=request.POST['warehouse']),
                          dt.date.fromisoformat(request.POST['day']), request.user)
        messages.success(request, f'{c.doc_no} 실사를 시작했습니다. 이 창고의 입출고가 멈춥니다.')
        return redirect('count_detail', c.pk)
    return redirect('count_list')


@guarded('inventory.change_stockcount')
def count_detail(request, pk):
    c = get_object_or_404(StockCount, pk=pk)
    lines = list(c.lines.select_related('item').order_by('item__code'))
    if request.method == 'POST' and 'cancel' in request.POST:
        ds.cancel_count(pk, request.user)
        messages.success(request, '실사를 취소했습니다. 이 창고의 입출고를 다시 할 수 있습니다.')
        return redirect('count_detail', pk)
    if request.method == 'POST':
        # 실사를 잠그고 다시 읽는다. 다른 사람이 그사이 확정했으면 센 수량을 바꾸지 않고,
        # 저장과 확정을 한 트랜잭션에서 해서 확정 직전에 다른 사람이 수량을 바꾸지 못하게 한다.
        with transaction.atomic():
            if StockCount.objects.select_for_update().get(pk=pk).status != 'OPEN':
                raise BusinessError('이미 확정한 실사입니다.')
            for l in lines:
                v = request.POST.get(f'cnt_{l.pk}')
                l.counted_qty = int(v) if v not in (None, '') else None
                l.save(update_fields=['counted_qty'])
            if 'confirm' in request.POST:
                try:
                    ds.confirm_count(c.pk, request.user)   # 안쪽 트랜잭션: 실패하면 확정만 되돌림
                    messages.success(request, '실사를 확정했습니다. 차이는 재고 조정으로 반영했습니다.')
                except BusinessError as e:
                    messages.error(request, f'센 수량은 저장했습니다. 확정은 못 했습니다: {e}')
            else:
                messages.success(request, '센 수량을 저장했습니다.')
        return redirect('count_detail', pk)
    return render(request, 'erp/count_detail.html', dict(c=c, lines=lines))
