"""2권 9장 화면: 창고 이동."""
import datetime as dt

from django import forms
from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse

from common.forms import LineFormSet, lines_of
from common.screens import DateField, Pick, show_list
from common.services import BusinessError
from common.web import guarded, scope_of, wh_scoped
from masters.models import Warehouse

from . import doc_services as ds
from .models import StockTransfer


def _whs(user):
    """내가 다룰 수 있는 창고(창고 권한 줄이 없으면 전체: 9장 규칙과 같다)."""
    qs = Warehouse.objects.filter(is_active=True).order_by('code')
    ids = [] if scope_of(user) == 'ALL' else list(user.warehouse_access.values_list('warehouse_id', flat=True))
    return qs.filter(pk__in=ids) if ids else qs


@guarded('inventory.view_stocktransfer')
def transfer_list(request):
    rows = wh_scoped(StockTransfer.objects.all(), request.user, 'from_wh') | wh_scoped(
        StockTransfer.objects.all(), request.user, 'to_wh')
    return show_list(request, '창고 이동', ['번호', '일자', '보낸 창고', '받은 창고', '내용'],
                     [[t.doc_no, str(t.transfer_date), t.from_wh.name, t.to_wh.name,
                       ', '.join(f'{l.item.name} {l.qty:,}' for l in t.lines.select_related('item'))]
                      for t in rows.distinct().select_related('from_wh', 'to_wh').order_by('-id')[:200]],
                     new=('옮기기', reverse('transfer_new')) if request.user.has_perm('inventory.add_stocktransfer') else None)


class TransferForm(forms.Form):
    from_wh = Pick(Warehouse.objects.none(), '보내는 창고')
    to_wh = Pick(Warehouse.objects.filter(is_active=True).order_by('code'), '받는 창고')
    day = DateField('일자', initial=dt.date.today)
    memo = forms.CharField(required=False, max_length=200, label='메모')

    def __init__(self, *a, user, **kw):
        super().__init__(*a, **kw)
        self.fields['from_wh'].queryset = _whs(user)        # 내 창고에서만 뺄 수 있다


@guarded('inventory.add_stocktransfer')
def transfer_new(request):
    head, lines = TransferForm(request.POST or None, user=request.user), LineFormSet(request.POST or None)
    if request.method == 'POST' and head.is_valid() and lines.is_valid():
        c = head.cleaned_data
        try:
            t = ds.transfer(c['from_wh'], c['to_wh'], c['day'], [(i, q) for i, q, _ in lines_of(lines)], request.user, c['memo'])
            messages.success(request, f'{t.doc_no} 옮겼습니다.')
            return redirect('transfer_list')
        except BusinessError as e:
            head.add_error(None, str(e))
    return render(request, 'erp/order_new.html', dict(head=head, lines=lines, title='창고 이동(단가는 비워 두세요)'))
