from django.shortcuts import get_object_or_404, render

from common.web import guarded, wh_scoped
from masters.models import Item

from .models import StockBalance, StockLedger, TransferLine


@guarded('inventory.view_stockbalance')
def stock_list(request):
    rows = wh_scoped(StockBalance.objects.select_related('item', 'warehouse'), request.user).order_by('item__code', 'warehouse__code')
    if request.GET.get('xlsx'):
        from urllib.parse import quote
        from common.excel import xlsx_response
        return xlsx_response(quote('재고현황.xlsx'), ['품목 코드', '품목', '창고', '수량', '평균 단가', '재고 금액'],
                             [(b.item.code, b.item.name, b.warehouse.name, b.qty, float(b.avg_cost), b.amount)
                              for b in rows])
    return render(request, 'erp/stock_list.html', dict(rows=rows))


@guarded('inventory.view_stockledger')
def ledger(request, item_id):
    item = get_object_or_404(Item, pk=item_id)
    rows = list(wh_scoped(StockLedger.objects.filter(item=item), request.user).select_related('warehouse', 'created_by').order_by('id'))
    # 창고 이동은 문서 번호도 보인다. 나간 줄과 들어온 줄이 같은 이동 줄을 가리킨다
    moves = dict(TransferLine.objects.filter(pk__in=[r.source_line_id for r in rows if r.source_type in (StockLedger.MOVE_OUT, StockLedger.MOVE_IN)])
                 .values_list('pk', 'transfer__doc_no'))
    for r in rows:
        r.ref = moves.get(r.source_line_id, '') if r.source_type in (StockLedger.MOVE_OUT, StockLedger.MOVE_IN) else ''
    return render(request, 'erp/ledger.html', dict(item=item, rows=rows))


def movement_rows(start, end, user=None):
    """재고 수불부: 품목·창고별 기초 / 기간 들어옴 / 기간 나감 / 기말. 원장만으로 계산한다. user 를 주면 맡은 창고만.
    start 이상 end 이하(날짜). moved_at 은 시각이라 end 다음 날 0시 미만으로 자른다."""
    import datetime as dt
    from django.db.models import Q, Sum
    from django.utils import timezone
    tz = timezone.get_current_timezone()
    s = timezone.make_aware(dt.datetime.combine(start, dt.time()), tz)
    e = timezone.make_aware(dt.datetime.combine(end + dt.timedelta(days=1), dt.time()), tz)
    before, within = Q(moved_at__lt=s), Q(moved_at__gte=s, moved_at__lt=e)
    qs = StockLedger.objects.filter(moved_at__lt=e)
    return ((wh_scoped(qs, user) if user else qs)
            .values('item__code', 'item__name', 'warehouse__name')
            .annotate(open_qty=Sum('qty', filter=before, default=0),
                      open_amt=Sum('amount', filter=before, default=0),
                      in_qty=Sum('qty', filter=within & Q(qty__gt=0), default=0),
                      in_amt=Sum('amount', filter=within & Q(qty__gt=0), default=0),
                      out_qty=Sum('qty', filter=within & Q(qty__lt=0), default=0),
                      out_amt=Sum('amount', filter=within & Q(qty__lt=0), default=0),
                      end_qty=Sum('qty', default=0), end_amt=Sum('amount', default=0))
            .order_by('item__code', 'warehouse__name'))


@guarded('inventory.view_stockledger')
def movement(request):
    import datetime as dt
    today = dt.date.today()
    try:
        start = dt.date.fromisoformat(request.GET.get('start') or today.replace(day=1).isoformat())
        end = dt.date.fromisoformat(request.GET.get('end') or today.isoformat())
    except ValueError:
        start, end = today.replace(day=1), today
    rows = list(movement_rows(start, end, request.user))
    if request.GET.get('xlsx'):
        from urllib.parse import quote
        from common.excel import xlsx_response
        return xlsx_response(quote(f'재고수불부_{start}_{end}.xlsx'),
                             ['품목 코드', '품목', '창고', '기초 수량', '기초 금액', '들어옴 수량', '들어옴 금액',
                              '나감 수량', '나감 금액', '기말 수량', '기말 금액'],
                             [(r['item__code'], r['item__name'], r['warehouse__name'], r['open_qty'], r['open_amt'],
                               r['in_qty'], r['in_amt'], -r['out_qty'], -r['out_amt'], r['end_qty'], r['end_amt'])
                              for r in rows])
    return render(request, 'erp/movement.html', dict(rows=rows, start=start, end=end))
