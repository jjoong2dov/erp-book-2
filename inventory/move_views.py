"""2권 9·18장 화면: 창고 이동, BOM, 조립."""
import datetime as dt

from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from common.forms import LineFormSet, lines_of
from common.screens import DateField, Pick, form_page, show_doc, show_list
from common.services import BusinessError
from common.web import guarded, scope_of, wh_scoped
from masters.models import Item, Warehouse

from . import assembly as asm
from . import doc_services as ds
from .models import AssemblyOrder, Bom, StockTransfer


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


@guarded('inventory.view_bom')
def bom_list(request):
    rows = [[b.product.name, b.version, ', '.join(f'{l.component.name} {l.qty:,}' for l in b.lines.select_related('component')),
             b.is_active] for b in Bom.objects.select_related('product').order_by('product__code', '-version')]
    return show_list(request, '자재 명세서(BOM)', ['제품', '버전', '완성품 1개에 드는 자재', '사용'], rows,
                     new=('새 버전 만들기', reverse('bom_new')) if request.user.has_perm('inventory.add_bom') else None,
                     links=[('조립 지시', reverse('assembly_list'))])


class BomForm(forms.Form):
    product = Pick(Item.objects.filter(is_active=True, stock_type='PRODUCT').order_by('code'), '제품')


@guarded('inventory.add_bom')
def bom_new(request):
    head, lines = BomForm(request.POST or None), LineFormSet(request.POST or None)
    if request.method == 'POST' and head.is_valid() and lines.is_valid():
        try:
            asm.save_bom(head.cleaned_data['product'], [(i, q) for i, q, _ in lines_of(lines)], request.user)
            messages.success(request, '새 버전을 만들었습니다. 이미 낸 조립 지시는 이전 버전 그대로입니다.')
            return redirect('bom_list')
        except BusinessError as e:
            head.add_error(None, str(e))
    return render(request, 'erp/order_new.html', dict(head=head, lines=lines, title='BOM 새 버전(단가는 비워 두세요)'))


@guarded('inventory.view_assemblyorder')
def assembly_list(request):
    rows = [[(o.doc_no, reverse('assembly_detail', args=[o.pk])), str(o.work_date), o.bom.product.name, o.qty,
             o.warehouse.name, o.get_status_display()] for o in wh_scoped(AssemblyOrder.objects.all(), request.user)
            .select_related('bom__product', 'warehouse').order_by('-id')[:200]]
    return show_list(request, '조립 지시', ['번호', '작업일', '제품', '수량', '창고', '상태'], rows,
                     new=('지시하기', reverse('assembly_new')) if request.user.has_perm('inventory.add_assemblyorder') else None,
                     links=[('BOM', reverse('bom_list'))])


class AssemblyForm(forms.Form):
    product = Pick(Item.objects.filter(is_active=True, boms__is_active=True).order_by('code'), '제품')
    qty = forms.IntegerField(min_value=1, label='만들 수량')
    warehouse = Pick(Warehouse.objects.none(), '창고')
    day = DateField('작업일', initial=dt.date.today)

    def __init__(self, *a, user, **kw):
        super().__init__(*a, **kw)
        self.fields['warehouse'].queryset = _whs(user)


@guarded('inventory.add_assemblyorder')
def assembly_new(request):
    def do(c):
        return 'assembly_detail', asm.create_assembly(c['product'], c['qty'], c['warehouse'], c['day'], request.user).pk
    return form_page(request, AssemblyForm(request.POST or None, user=request.user), '조립 지시', do)


@guarded('inventory.view_assemblyorder')
def assembly_detail(request, pk):
    o = get_object_or_404(wh_scoped(AssemblyOrder.objects.all(), request.user).select_related('bom__product', 'warehouse'), pk=pk)
    acts = []
    if o.status == 'DRAFT':
        table = ('자재 소요', ['자재', '필요', '지금 재고', '모자람'],
                 [[i.name, need, have, short] for i, need, have, short in asm.requirement(o.bom, o.qty, o.warehouse)])
        if request.user.has_perm('inventory.change_assemblyorder'):
            acts = [dict(label='조립 완료', url=reverse('assembly_act', args=[pk, 'complete'])),
                    dict(label='지시 취소', url=reverse('assembly_act', args=[pk, 'cancel']), style='outline-danger')]
    else:
        table = ('투입한 자재', ['자재', '수량', '금액'],
                 [[l.component.name, l.qty, l.amount] for l in o.lines.select_related('component')])
    return show_doc(request, f'조립 {o.doc_no}', o.get_status_display(),
                    [('제품', f'{o.bom.product} ({o.bom.version}번째 버전)'), ('수량', o.qty), ('창고', o.warehouse.name),
                     ('작업일', str(o.work_date)), ('완성품 원가', o.amount)], [table], acts,
                    note='완성품 원가는 자재비만 모은 값입니다.')


@require_POST
@guarded('inventory.change_assemblyorder')
def assembly_act(request, pk, action):
    get_object_or_404(wh_scoped(AssemblyOrder.objects.all(), request.user), pk=pk)
    do = {'complete': asm.complete_assembly, 'cancel': asm.cancel_assembly}.get(action)
    if do is None:
        raise BusinessError('없는 동작입니다.')
    do(pk, request.user)
    messages.success(request, '처리했습니다.')
    return redirect('assembly_detail', pk)
