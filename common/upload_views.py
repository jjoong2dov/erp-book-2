"""2권 19장: 기초잔액 업로드 화면. 재고와 거래처 잔액을 함께 넣으므로 두 권한이 모두 있어야 한다."""
import datetime as dt
from urllib.parse import quote

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from masters.models import Warehouse

from . import upload as up
from .excel import xlsx_response
from .models import UploadBatch
from .services import BusinessError
from .web import guarded, wh_scoped

both = permission_required(['inventory.add_stockopening', 'finance.add_partneropeningbalance'], raise_exception=True)


@guarded('inventory.add_stockopening')
@both
def opening_upload(request):
    if request.method == 'POST':
        f = request.FILES.get('file')
        try:
            as_of = dt.date.fromisoformat(request.POST.get('as_of', ''))
        except ValueError:
            as_of = None
        if not f or as_of is None:
            raise BusinessError('기준일과 엑셀 파일을 모두 고르세요.')
        if f.size > up.MAX_BYTES:                      # 읽기 전에 크기부터
            raise BusinessError('5MB 보다 큰 파일은 올릴 수 없습니다.')
        return redirect('opening_preview', up.start_upload(f.name, f.read(), as_of, request.user).pk)
    return render(request, 'erp/upload_form.html', dict(rows=UploadBatch.objects.order_by('-pk')[:20], headers=up.HEADERS))


def _batch(request, pk):
    """남이 올린 파일에 내가 맡지 않은 창고가 들어 있으면 없는 것으로 답한다."""
    b = get_object_or_404(UploadBatch, pk=pk)
    if b.created_by_id != request.user.pk:
        mine = set(wh_scoped(Warehouse.objects.all(), request.user, '').values_list('code', flat=True))
        known = set(Warehouse.objects.values_list('code', flat=True))
        if {r['cells'][2] for r in b.rows} & known - mine:
            raise Http404
    return b


@guarded('inventory.add_stockopening')
@both
def opening_preview(request, pk):
    b = _batch(request, pk)
    live = b.status == 'PREVIEW'
    checked = up.validate(b.rows, request.user) if live else [dict(r, errors=[]) for r in b.rows]      # 확정 뒤에는 읽은 그대로
    return render(request, 'erp/upload_preview.html',
                  dict(b=b, checked=checked, s=up.summary(checked) if live else None, headers=up.HEADERS))


@require_POST
@guarded('inventory.add_stockopening')
@both
def opening_confirm(request, pk):
    b = _batch(request, pk)
    try:
        up.confirm_upload(b.pk, request.user)
        messages.success(request, '기초잔액을 모두 넣었습니다.')
    except BusinessError as e:
        messages.error(request, str(e))
    return redirect('opening_preview', b.pk)


@guarded('inventory.add_stockopening')
@both
def opening_template(request):
    return xlsx_response(quote('기초잔액_양식.xlsx'), up.HEADERS, [
        ('재고', 'P001', 'W1', 20, 450, None), ('미수금', 'C001', None, None, None, 50000)])
