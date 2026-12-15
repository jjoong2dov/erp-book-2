"""2권 11~13장 화면: 분개 전표, 시산표, 손익계산서, 재무상태표, 장부 대사, 회계 시작."""
import datetime as dt

from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from common.screens import DateField, Pick, form_page, month_of, post_day, show_doc, show_list, today
from common.services import BusinessError
from common.web import guarded
from masters.models import Partner

from . import reports, services as acc
from .models import Account, JournalEntry

LIMIT = '이 표에는 감가상각·대손·미지급 비용 같은 결산 조정이 없습니다. 신고·결산 자료는 회계 담당자나 세무 대리인이 확인해야 합니다.'


SOURCES = {'MANUAL': '직접 쓴 전표', 'OPENING': '기초잔액', 'RECEIPT': '입고', 'SHIPMENT': '출고', 'RETURN': '반품', 'ADJUST': '재고 조정',
           'PAYMENT': '수금·지급', 'ASSEMBLY': '조립', 'PAYROLL': '급여 확정', 'PAYOUT': '급여 지급'}


def _range(ym):
    first = dt.date(int(ym[:4]), int(ym[4:]), 1)
    return first, (first + dt.timedelta(32)).replace(day=1) - dt.timedelta(1)


@guarded('accounting.view_journalentry')
def journal_list(request):
    ym = month_of(request)
    start, end = _range(ym)
    rows = []
    for e in JournalEntry.objects.filter(entry_date__range=(start, end)).prefetch_related('lines__account').order_by('-entry_date', '-id')[:300]:
        lines = list(e.lines.all())
        rows.append([(e.doc_no, reverse('journal_detail', args=[e.pk])), str(e.entry_date), e.memo,
                     ', '.join(dict.fromkeys(l.account.name for l in lines)), sum(l.debit for l in lines), e.get_status_display()])
    return show_list(request, '분개 전표', ['번호', '일자', '내용', '계정', '금액', '상태'], rows, month=ym,
                     new=('직접 쓰기', reverse('journal_new')) if request.user.has_perm('accounting.add_journalentry') else None)


@guarded('accounting.view_journalentry')
def journal_detail(request, pk):
    e = get_object_or_404(JournalEntry, pk=pk)
    reversal = JournalEntry.objects.filter(reverses=e).first()
    acts = []
    if request.user.has_perm('accounting.change_journalentry') and e.source_type == 'MANUAL':
        if e.status == 'DRAFT':
            acts = [dict(label='확정', url=reverse('journal_post', args=[pk]))]
        elif not reversal and not e.reverses_id:
            acts = [dict(label='역분개', url=reverse('journal_reverse', args=[pk]), style='outline-danger',
                         fields=[('day', '역분개 일자', 'date', today())])]
    facts = [('일자', str(e.entry_date)), ('내용', e.memo), ('어디서 왔나', SOURCES.get(e.source_type, e.source_type))]
    if e.reverses:
        facts.append(('역분개한 원래 전표', (e.reverses.doc_no, reverse('journal_detail', args=[e.reverses_id]))))
    if reversal:
        facts.append(('이 전표의 역분개', (reversal.doc_no, reverse('journal_detail', args=[reversal.pk]))))
    return show_doc(
        request, f'분개 {e.doc_no}', e.get_status_display(), facts,
        [('', ['계정', '차변', '대변', '거래처', '메모'],
          [[str(l.account), l.debit, l.credit, l.partner.name if l.partner else '', l.memo]
           for l in e.lines.select_related('account', 'partner').order_by('id')])], acts,
        note='' if e.source_type == 'MANUAL' else '업무 문서에서 자동으로 만든 전표입니다. 잘못은 원래 문서의 반품·취소·정정으로 고칩니다.')


class EntryForm(forms.Form):
    day = DateField('일자', initial=dt.date.today)
    memo = forms.CharField(max_length=200, label='내용')
    post = forms.BooleanField(required=False, label='바로 확정')


class LineForm(forms.Form):
    account = Pick(Account.objects.filter(is_active=True), '계정', required=False)
    debit = forms.IntegerField(min_value=0, required=False, label='차변')
    credit = forms.IntegerField(min_value=0, required=False, label='대변')
    partner = Pick(Partner.objects.order_by('code'), '거래처(외상 계정일 때)', required=False)
    memo = forms.CharField(max_length=100, required=False, label='메모')

    def clean(self):
        c = super().clean()
        if c.get('account') and not (c.get('debit') or c.get('credit')):
            raise forms.ValidationError('차변이나 대변에 금액을 넣으세요.')
        if not c.get('account') and (c.get('debit') or c.get('credit')):
            raise forms.ValidationError('계정을 고르세요.')
        if c.get('account') and c['account'].code in ('108', '251') and not c.get('partner'):
            raise forms.ValidationError('외상매출금·외상매입금 줄은 거래처가 있어야 합니다.')
        return c


EntryLines = forms.formset_factory(LineForm, extra=6)


@guarded('accounting.add_journalentry')
def journal_new(request):
    head, lines = EntryForm(request.POST or None), EntryLines(request.POST or None)
    if request.method == 'POST' and head.is_valid() and lines.is_valid():
        c = head.cleaned_data
        try:
            if c['post'] and not request.user.has_perm('accounting.change_journalentry'):
                raise BusinessError('확정할 권한이 없습니다. "바로 확정"을 끄고 저장하면 다른 사람이 확정합니다.')
            e = acc.create_entry(c['day'], [(l['account'].code, l['debit'] or 0, l['credit'] or 0, l['partner'], l['memo'])
                                            for l in lines.cleaned_data if l.get('account')],
                                 request.user, memo=c['memo'], post=c['post'])
            messages.success(request, f'{e.doc_no} 저장했습니다.')
            return redirect('journal_detail', e.pk)
        except BusinessError as err:
            head.add_error(None, str(err))
    return render(request, 'erp/v2_lines.html', dict(head=head, lines=lines, title='분개 직접 쓰기'))


def _manual(pk):
    e = get_object_or_404(JournalEntry, pk=pk)
    if e.source_type != 'MANUAL':
        raise BusinessError('자동으로 만든 전표는 원래 문서에서 고치세요.')
    return e


@require_POST
@guarded('accounting.change_journalentry')
def journal_post(request, pk):
    acc.post_entry(_manual(pk).pk, request.user)
    messages.success(request, '확정했습니다.')
    return redirect('journal_detail', pk)


@require_POST
@guarded('accounting.change_journalentry')
def journal_reverse(request, pk):
    r = acc.reverse_entry(_manual(pk).pk, post_day(request), request.user)
    messages.success(request, f'{r.doc_no} 역분개를 만들었습니다.')
    return redirect('journal_detail', r.pk)


@guarded('accounting.view_journalentry')
def trial_balance(request):
    ym = month_of(request)
    rows = reports.trial_balance(*_range(ym))
    table = [[r['code'], r['name'], r['opening'], r['debit'], r['credit'], r['closing']] for r in rows]
    table.append(['', '합계', *(sum(r[k] for r in rows) for k in ('opening', 'debit', 'credit', 'closing'))])
    return show_list(request, '시산표', ['코드', '계정', '기초', '차변', '대변', '기말'], table if rows else [], month=ym,
                     note='기초·기말은 차변에서 대변을 뺀 값이라 합계가 0이어야 합니다.')


@guarded('accounting.view_journalentry')
def income(request):
    ym = month_of(request)
    s = reports.income_statement(*_range(ym))
    rows = [[c, n, a] for c, n, a in s['lines']]
    rows += [['', '수익 합계', s['revenue']], ['', '비용 합계', s['expense']], ['', '이달 손익', s['net']]]
    return show_list(request, '손익계산서', ['코드', '계정', '금액'], rows, month=ym, note=LIMIT)


@guarded('accounting.view_journalentry')
def position(request):
    ym = month_of(request)
    end = _range(ym)[1]
    b = reports.balance_sheet(end)
    heads = ['코드', '계정', '금액']
    return show_doc(request, f'재무상태표 {end}', facts=[('자산 합계', b['total_assets']), ('부채·자본 합계', b['total_liab_equity'])],
                    tables=[('자산', heads, b['assets']), ('부채', heads, b['liabilities']), ('자본', heads, b['equity'])],
                    note=LIMIT, month=ym)


@guarded('accounting.view_journalentry')
def reconcile(request):
    rows = [[c, n, b, w, b - w] for c, n, b, w in reports.reconcile_books()]
    note = ('회계를 아직 시작하지 않았습니다.' if acc.book_start() is None else
            '장부와 업무 데이터가 다른 줄입니다. 원인을 찾아야 회계 마감을 할 수 있습니다.' if rows else '장부와 업무 데이터가 모두 맞습니다.')
    note += ' 누가 거래를 확정하는 순간에 열면 잠깐 다르게 보일 수 있으니, 차이가 나오면 먼저 다시 열어 보세요.' if rows else ''
    return show_list(request, '장부 대사', ['계정', '이름', '장부', '업무', '차이'], rows, note=note)


class OpenForm(forms.Form):
    start = DateField('장부 시작일(달의 1일)')
    cash = forms.IntegerField(min_value=0, label='예금 잔액')
    capital = forms.IntegerField(min_value=0, initial=0, label='자본금')
    payable = forms.IntegerField(min_value=0, required=False, label='미지급금(시작일 전 급여가 있을 때)')
    withheld = forms.IntegerField(min_value=0, required=False, label='예수금(시작일 전 급여가 있을 때)')


@guarded('accounting.add_booksetup')
def books_open(request):
    def do(c):
        acc.open_books(c['start'], c['cash'], request.user, c['capital'], payable=c['payable'], withheld=c['withheld'])
        return 'trial_balance'
    return form_page(request, OpenForm(request.POST or None), '회계 시작(한 번만)', do, '장부를 시작했습니다.')
