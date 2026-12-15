from django import forms
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.backends.postgresql.psycopg_any import DateRange
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from common.web import guarded
from inventory.models import BomLine

from .models import Item, Partner, PartnerPrice


class PartnerForm(forms.ModelForm):
    class Meta:
        model = Partner
        fields = ['code', 'name', 'type', 'biz_no', 'is_active']
        labels = {'code': '코드', 'name': '이름', 'type': '구분', 'biz_no': '사업자번호', 'is_active': '사용'}


class ItemForm(forms.ModelForm):
    class Meta:
        model = Item
        fields = ['code', 'name', 'category', 'unit_code', 'stock_type', 'is_active']
        labels = {'code': '코드', 'name': '이름', 'category': '분류', 'stock_type': '재고 종류', 'unit_code': '단위', 'is_active': '사용'}

    def clean_stock_type(self):
        t = self.cleaned_data['stock_type']
        if self.instance.pk and t != Item.objects.get(pk=self.instance.pk).stock_type and (
                self.instance.ledger.exists() or self.instance.boms.exists() or BomLine.objects.filter(component=self.instance).exists()):
            raise forms.ValidationError('거래나 자재 명세서가 있는 품목의 재고 종류는 바꿀 수 없습니다. 새 품목을 만드세요.')
        return t


def _list(request, model, title, new_url, edit_url, cols):
    q = request.GET.get('q', '')
    rows = model.objects.order_by('code')
    if q:
        rows = rows.filter(Q(code__icontains=q) | Q(name__icontains=q))
    return render(request, 'erp/master_list.html', dict(rows=rows[:200], q=q, title=title,
                  new_url=new_url, edit_url=edit_url, cols=cols))


def _edit(request, model, form_cls, pk, title, back):
    obj = get_object_or_404(model, pk=pk) if pk else None
    form = form_cls(request.POST or None, instance=obj)
    if request.method == 'POST' and form.is_valid():
        o = form.save(commit=False)
        if not obj:
            o.created_by = request.user
        o.updated_by = request.user
        try:
            with transaction.atomic():
                o.save()
        except IntegrityError:          # 화면을 연 사이 거래나 자재 명세서가 생겼거나, 같은 코드가 먼저 들어갔다
            form.add_error(None, '그사이 다른 자료가 들어가 저장할 수 없습니다. 화면을 새로 열어 확인하세요.')
        else:
            messages.success(request, '저장했습니다.')
            return redirect(back)
    return render(request, 'erp/form.html', dict(form=form, title=title))


@guarded('masters.view_partner')
def partner_list(request):
    return _list(request, Partner, '거래처', 'partner_new', 'partner_edit',
                 [('code', '코드'), ('name', '이름'), ('get_type_display', '구분'), ('is_active', '사용')])


@guarded('masters.change_partner')
def partner_edit(request, pk=None):
    return _edit(request, Partner, PartnerForm, pk, '거래처', 'partner_list')


@guarded('masters.view_item')
def item_list(request):
    return _list(request, Item, '품목', 'item_new', 'item_edit',
                 [('code', '코드'), ('name', '이름'), ('category', '분류'), ('unit_code', '단위'), ('is_active', '사용')])


@guarded('masters.change_item')
def item_edit(request, pk=None):
    return _edit(request, Item, ItemForm, pk, '품목', 'item_list')


class PriceForm(forms.Form):
    partner = forms.ModelChoiceField(Partner.objects.filter(is_active=True).order_by('code'), label='거래처')
    item = forms.ModelChoiceField(Item.objects.filter(is_active=True).order_by('code'), label='품목')
    kind = forms.ChoiceField(choices=[('BUY', '매입'), ('SELL', '매출')], label='구분')
    price = forms.IntegerField(min_value=0, label='단가(원)')
    start = forms.DateField(label='적용 시작일', widget=forms.DateInput(attrs={'type': 'date'}))
    end = forms.DateField(required=False, label='적용 끝(이 날은 포함 안 함, 비우면 계속)',
                          widget=forms.DateInput(attrs={'type': 'date'}))

    def clean(self):
        c = super().clean()
        if c.get('start') and c.get('end') and c['end'] <= c['start']:
            raise forms.ValidationError('끝 날짜는 시작일보다 뒤여야 합니다.')
        return c


@guarded('masters.view_partnerprice')
def price_list(request):
    rows = PartnerPrice.objects.select_related('partner', 'item').order_by('partner__code', 'item__code', 'kind', 'period')
    return render(request, 'erp/price_list.html', dict(rows=rows[:300]))


@guarded('masters.add_partnerprice')
def price_new(request):
    form = PriceForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        c = form.cleaned_data
        try:
            with transaction.atomic():
                PartnerPrice.objects.create(partner=c['partner'], item=c['item'], kind=c['kind'],
                                            price=c['price'], period=DateRange(c['start'], c['end'], '[)'),
                                            created_by=request.user, updated_by=request.user)
        except IntegrityError as e:
            if 'ex_partner_price_period' in str(e):
                form.add_error(None, '같은 거래처·품목·구분에 적용 기간이 겹치는 단가가 이미 있습니다. 앞 단가의 끝 날짜를 먼저 정하세요.')
                return render(request, 'erp/form.html', dict(form=form, title='거래처별 단가'))
            raise
        messages.success(request, '저장했습니다.')
        return redirect('price_list')
    return render(request, 'erp/form.html', dict(form=form, title='거래처별 단가'))



@guarded('masters.change_partnerprice')
def price_end(request, pk):
    if request.method == 'POST':
        import datetime as dt
        from .services import end_price
        end_price(pk, dt.date.fromisoformat(request.POST['end']), request.user)
        messages.success(request, '끝 날짜를 정했습니다. 이제 그날부터의 새 단가를 넣을 수 있습니다.')
    return redirect('price_list')
