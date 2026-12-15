import datetime as dt

from django import forms
from django.contrib import messages
from django.db import transaction
from django.db.models import F, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from common.screens import post_day, show_list
from common.web import guarded
from masters.models import Partner

from . import services as fs
from .models import Payment, PeriodClose, TradeVoucher


@guarded('finance.view_tradevoucher')
def voucher_list(request):
    rows = TradeVoucher.objects.select_related('partner').order_by('-voucher_date', '-id')
    g = request.GET
    if g.get('kind'):
        rows = rows.filter(kind=g['kind'])
    if g.get('start'):
        rows = rows.filter(voucher_date__gte=g['start'])
    if g.get('end'):
        rows = rows.filter(voucher_date__lte=g['end'])
    if g.get('xlsx'):
        from urllib.parse import quote
        from common.excel import xlsx_response
        return xlsx_response(quote('거래전표.xlsx'),
                             ['번호', '일자', '구분', '거래처', '원문서', '공급가', '부가세', '합계', '결제', '남음'],
                             [(v.doc_no, v.voucher_date, v.get_kind_display(), v.partner.name, v.source_type,
                               v.supply_amount, v.vat, v.total, v.paid, v.outstanding) for v in rows])
    totals = rows.aggregate(s=Sum('supply_amount'), v=Sum('vat'), t=Sum('total'))
    return render(request, 'erp/voucher_list.html', dict(rows=rows[:300], q=g, totals=totals))


@guarded('finance.view_tradevoucher')
def balance_list(request):
    rows = [(p, {**fs.partner_balance(p), **fs.advances(p)}) for p in Partner.objects.order_by('code')]
    return render(request, 'erp/balance_list.html', dict(rows=rows))


class PaymentForm(forms.Form):
    kind = forms.ChoiceField(choices=Payment._meta.get_field('kind').choices, label='구분')
    partner = forms.ModelChoiceField(Partner.objects.filter(is_active=True).order_by('code'), label='거래처')
    day = forms.DateField(initial=dt.date.today, label='일자', widget=forms.DateInput(attrs={'type': 'date'}))
    amount = forms.IntegerField(min_value=1, label='금액(원)')
    memo = forms.CharField(required=False, label='메모')


@guarded('finance.add_payment')
def payment_new(request):
    form = PaymentForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        c = form.cleaned_data
        p = fs.record_payment(c['kind'], c['partner'], c['day'], c['amount'], request.user, memo=c['memo'])
        messages.success(request, f'{p.doc_no} 저장했습니다. 이제 전표에 맞추세요.')
        return redirect('payment_detail', p.pk)
    return render(request, 'erp/form.html', dict(form=form, title='수금·지급 입력'))


PURPOSES = {'TRADE': '거래 대금', 'EXPENSE': '지출 결의', 'REFUND': '환급'}


@guarded('finance.add_paymentallocation')
def payment_list(request):
    """2권 10장: 지난번에 받은 돈을 다시 찾아 전표에 맞춘다. ?left=1 이면 아직 남은 것만."""
    qs = Payment.objects.select_related('partner').order_by('-paid_date', '-id')
    only = request.GET.get('left') == '1'
    if only:
        qs = qs.filter(purpose='TRADE', amount__gt=F('allocated') + F('refunded'))
    rows = [[(p.doc_no, reverse('payment_detail', args=[p.pk])), str(p.paid_date), p.get_kind_display(), PURPOSES[p.purpose], p.partner.name,
             p.amount, p.allocated, p.amount - p.allocated - p.refunded if p.purpose == 'TRADE' else '', p.memo] for p in qs[:300]]
    link = ('모두 보기', reverse('payment_list')) if only else ('아직 남은 것만', reverse('payment_list') + '?left=1')
    return show_list(request, '수금·지급', ['번호', '일자', '구분', '용도', '거래처', '금액', '맞춘 금액', '남은 금액', '메모'], rows, links=[link],
                     new=('입력', reverse('payment_new')) if request.user.has_perm('finance.add_payment') else None)


@guarded('finance.add_paymentallocation')
def payment_detail(request, pk):
    p = get_object_or_404(Payment, pk=pk)
    if request.method == 'POST':
        day = post_day(request)      # 맞춘 날. 3월에 받은 돈을 4월 전표에 맞추면 4월의 일이다(2권 10장)
        with transaction.atomic():   # 여러 전표에 나눠 맞출 때 하나라도 틀리면 모두 되돌린다
            for v in _open_vouchers(p):
                a = int(request.POST.get(f'amt_{v.pk}') or 0)
                if a > 0:
                    fs.allocate(p.pk, v.pk, a, request.user, day=day)
        messages.success(request, '맞췄습니다.')
        return redirect('payment_detail', pk)
    undone = set(p.allocations.filter(amount__lt=0).values_list('reverses_id', flat=True))
    allocations = list(p.allocations.select_related('voucher').order_by('id'))
    for a in allocations:
        a.undone = a.pk in undone
        a.undo_day = max(dt.date.today(), a.alloc_date or p.paid_date)
    return render(request, 'erp/payment_detail.html', dict(
        p=p, vouchers=_open_vouchers(p) if p.purpose == 'TRADE' else [], allocations=allocations,
        left=p.amount - p.allocated - p.refunded, today=max(dt.date.today(), p.paid_date)))


def _open_vouchers(p):
    kind = 'SALES' if p.kind == 'IN' else 'PURCHASE'
    return [v for v in TradeVoucher.objects.filter(partner=p.partner, kind=kind, total__gt=0).order_by('voucher_date', 'id')
            if v.paid < v.total]


@guarded('finance.add_periodclose')
def close_list(request):
    if request.method == 'POST':
        ym = request.POST.get('yyyymm', '').replace('-', '')
        if request.POST.get('reopen'):                  # 2권 13장: 마감 풀기(권한·순서는 서비스가 검사)
            fs.reopen_period(ym, request.user, request.POST['reopen'], request.POST.get('reason', '').strip())
            messages.success(request, f'{ym[:4]}-{ym[4:]} 마감을 풀었습니다. 고친 뒤 다시 마감하세요.')
            return redirect('close_list')
        if len(ym) != 6 or not ym.isdigit():
            messages.error(request, '마감할 달을 고르세요.')
        else:
            fs.close_period(ym, request.user, kind=request.POST.get('kind', 'TRADE'))
            messages.success(request, f'{ym[:4]}-{ym[4:]} 을(를) 마감했습니다. 이 달까지는 더 바꿀 수 없습니다.')
        return redirect('close_list')
    return render(request, 'erp/close_list.html', dict(rows=PeriodClose.objects.order_by('-yyyymm', 'pk'), kinds=PeriodClose.KINDS))
