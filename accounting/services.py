"""2권 11장: 분개 전표 만들기·확정·역분개, 회계 전환(기초잔액)."""
from django.db import connection, transaction
from django.db.models import Sum

from common.services import BusinessError, audit, next_doc_no
from finance.services import ensure_period_open

from .models import Account, BookSetup, JournalEntry, JournalLine


def _account(code):
    try:
        a = Account.objects.get(code=code)
    except Account.DoesNotExist:
        raise BusinessError(f'없는 계정과목입니다: {code}')
    if not a.is_active:
        raise BusinessError(f'쓰지 않는 계정과목입니다: {a}')
    return a


def _after_start(day):
    """장부 시작일 앞 날짜의 확정 전표는 기초잔액과 겹친다. 만들기·확정·역분개가 모두 여기서 본다."""
    start = book_start()
    if start and day < start:
        raise BusinessError(f'장부 시작일({start}) 앞 날짜로는 쓸 수 없습니다. 기초잔액과 겹칩니다.')


@transaction.atomic
def create_entry(day, lines, user, source_type='MANUAL', source_id=None, memo='', post=True):
    """lines: [(계정 코드, 차변, 대변, 거래처 또는 None, 메모), ...]
    DB 트리거도 차대를 검사하지만, 사람이 읽을 메시지를 먼저 주려고 여기서도 본다."""
    if len(lines) < 2:
        raise BusinessError('분개는 줄이 두 개 이상이어야 합니다.')
    d = sum(l[1] for l in lines)
    c = sum(l[2] for l in lines)
    if d != c:
        raise BusinessError(f'차변 합계 {d:,}원과 대변 합계 {c:,}원이 다릅니다.')
    for code, debit, credit, partner, _ in lines:
        if code in ('108', '251') and partner is None:
            raise BusinessError(f'{code}: 외상매출금·외상매입금 줄은 거래처가 있어야 합니다.')
        if not ((debit > 0 and credit == 0) or (debit == 0 and credit > 0)):
            raise BusinessError(f'{code}: 한 줄은 차변이나 대변 한쪽에만 금액을 적습니다.')
    if post:
        ensure_period_open(day, 'BOOKS')   # 13장: 회계 마감 기준
    _after_start(day)                      # 잠금을 잡은 뒤에 본다(회계 전환과 겹쳐도 시작일을 놓치지 않게)
    e = JournalEntry.objects.create(doc_no=next_doc_no('JE', day), entry_date=day, source_type=source_type,
                                    source_id=source_id, memo=memo, created_by=user, updated_by=user)
    for code, debit, credit, partner, lmemo in lines:
        JournalLine.objects.create(entry=e, account=_account(code), debit=debit, credit=credit,
                                   partner=partner, memo=lmemo)
    if post:
        e.status = JournalEntry.POSTED
        e.save(update_fields=['status'])
    audit(user, 'JOURNAL' if post else 'CREATE', e, after={'doc_no': e.doc_no, 'amount': d, 'source': f'{source_type}:{source_id}'})
    return e


@transaction.atomic
def post_entry(entry_id, user):
    e = JournalEntry.objects.select_for_update().get(pk=entry_id)   # 줄 넣기(트리거의 FOR SHARE)와 부딪친다
    if e.status != JournalEntry.DRAFT:
        raise BusinessError('이미 확정한 전표입니다.')
    ensure_period_open(e.entry_date, 'BOOKS')
    _after_start(e.entry_date)
    agg = e.lines.aggregate(d=Sum('debit'), c=Sum('credit'))
    if (agg['d'] or 0) != (agg['c'] or 0) or e.lines.count() < 2:
        raise BusinessError(f'차변 {agg["d"] or 0:,}원, 대변 {agg["c"] or 0:,}원 — 맞지 않아 확정할 수 없습니다.')
    e.status, e.updated_by = JournalEntry.POSTED, user
    e.save(update_fields=['status', 'updated_by', 'updated_at'])
    audit(user, 'POST', e)
    return e


@transaction.atomic
def reverse_entry(entry_id, day, user, memo=''):
    """역분개: 원래 전표는 그대로 두고, 차변·대변을 바꾼 전표를 하나 더 확정한다."""
    e = JournalEntry.objects.select_for_update().get(pk=entry_id)
    if e.status != JournalEntry.POSTED:
        raise BusinessError('확정한 전표만 역분개합니다. 작성 중인 전표는 고치면 됩니다.')
    if e.reverses_id:
        raise BusinessError('역분개 전표를 다시 역분개할 수 없습니다. 원래 거래를 새로 분개하세요.')
    if JournalEntry.objects.filter(reverses=e).exists():
        raise BusinessError('이미 역분개한 전표입니다.')
    ensure_period_open(day, 'BOOKS')
    _after_start(day)
    r = JournalEntry.objects.create(doc_no=next_doc_no('JE', day), entry_date=day, source_type=e.source_type,
                                    source_id=e.source_id, memo=memo or f'{e.doc_no} 역분개', reverses=e,
                                    created_by=user, updated_by=user)
    for l in e.lines.all():
        JournalLine.objects.create(entry=r, account=l.account, debit=l.credit, credit=l.debit, partner=l.partner,
                                   memo=l.memo)
    r.status = JournalEntry.POSTED
    r.save(update_fields=['status'])
    audit(user, 'REVERSE', r, after={'of': e.doc_no})
    return r


def balance(code, until=None, partner=None):
    """계정 잔액(차변 - 대변). until 이 있으면 그날까지. 자산·비용은 +, 부채·자본·수익은 - 로 나온다."""
    qs = JournalLine.objects.filter(account__code=code, entry__status='POSTED')
    if until:
        qs = qs.filter(entry__entry_date__lte=until)
    if partner is not None:
        qs = qs.filter(partner=partner)
    agg = qs.aggregate(d=Sum('debit'), c=Sum('credit'))
    return (agg['d'] or 0) - (agg['c'] or 0)


# ---- 회계 전환 ----

@transaction.atomic
def open_books(start_date, cash, user, capital=0, payable=None, withheld=None):
    """전환일의 기초잔액 전표를 한 장 만든다. 1권 데이터에서 거래처 잔액·재고 금액을 가져오고,
    보통예금(cash)·자본금(capital)은 사람이 통장·등기부를 보고 넣는다. 남는 차이는 이월이익잉여금.

    재고 원장에는 '업무 날짜'가 아니라 확정한 시각이 남으므로, 전환일 이후 거래가 이미 있으면
    전환일 기준 잔액을 정확히 만들 수 없다 → 그런 거래가 있으면 거부한다(전환일 아침, 업무 전에 실행)."""
    from finance.models import Payment, TradeVoucher
    from finance.services import partner_balance
    from inventory.models import AssemblyOrder, StockAdjustment
    from masters.models import Partner
    # 잔액을 읽는 사이 다른 확정이 끼어들면 그 거래는 기초잔액에도 분개에도 없게 된다.
    # 모든 확정은 ensure_period_open 에서 이 표에 SHARE 잠금을 걸므로, 여기서 더 센 잠금을 잡으면 끝날 때까지 기다린다
    with connection.cursor() as cur:
        cur.execute('LOCK TABLE finance_periodclose IN SHARE ROW EXCLUSIVE MODE')
    if BookSetup.objects.exists():
        raise BusinessError('이미 기초잔액을 만들었습니다. 틀린 금액은 장부 시작일로 조정 분개를 넣어 고치세요(11장).')
    # 연습으로 확정한 분개는 원래 전표와 역분개가 모두 시작일 앞에서 짝을 이뤄야 한다.
    # 계정 합계만 보면 A 거래처 +10만 원과 B 거래처 -10만 원이 서로 지워져 통과한다
    for e in JournalEntry.objects.filter(status='POSTED', reverses=None).order_by('pk'):
        r = JournalEntry.objects.filter(reverses=e, status='POSTED').first()
        if r is None or max(e.entry_date, r.entry_date) >= start_date:
            raise BusinessError(f'전환 전에 확정한 분개 {e.doc_no} 이(가) 남아 있습니다. 기초잔액과 겹치므로 '
                                '장부 시작일 앞 날짜로 역분개한 뒤 하세요.')
    if (TradeVoucher.objects.filter(voucher_date__gte=start_date).exists()
            or Payment.objects.filter(paid_date__gte=start_date).exists()
            or StockAdjustment.objects.filter(adjust_date__gte=start_date).exists()
            or AssemblyOrder.objects.filter(status='DONE', work_date__gte=start_date).exists()):
        raise BusinessError('전환일 이후 날짜의 거래가 이미 있습니다. 전환일을 바꾸거나 거래 전에 실행하세요.')
    payable, withheld = _payroll_opening(start_date, payable, withheld)
    lines = []
    if payable:
        lines.append(('253', 0, payable, None, '기초 미지급금(급여·회사 부담 보험료)'))
    if withheld:
        lines.append(('254', 0, withheld, None, '기초 예수금(직원 공제)'))
    if cash:
        lines.append(('103', cash, 0, None, '통장 잔액'))
    for p in Partner.objects.order_by('code'):
        b = partner_balance(p)
        r, pay = b['receivable'], b['payable']
        # 12장과 같게 108·251 한 계정에서 부호로(미리 받은 돈은 108 대변). 선수금·선급금으로 나눠 보이는 건 13장
        if r > 0:
            lines.append(('108', r, 0, p, '기초 외상매출금'))
        elif r < 0:
            lines.append(('108', 0, -r, p, '기초 선수금'))
        if pay > 0:
            lines.append(('251', 0, pay, p, '기초 외상매입금'))
        elif pay < 0:
            lines.append(('251', -pay, 0, p, '기초 선급금'))
    for acc, name, stock in stock_by_account():
        if stock:
            lines.append((acc, stock, 0, None, f'기초 {name}'))
    if capital:
        lines.append(('331', 0, capital, None, '자본금'))
    if not lines:
        raise BusinessError('옮길 잔액이 하나도 없습니다. 통장 잔액이나 자본금을 넣으세요.')
    diff = sum(l[1] for l in lines) - sum(l[2] for l in lines)
    if diff > 0:
        lines.append(('375', 0, diff, None, '차액(이월이익잉여금)'))
    elif diff < 0:
        lines.append(('375', -diff, 0, None, '차액(이월결손금)'))
    e = create_entry(start_date, lines, user, source_type='OPENING', source_id=None, memo='회계 전환 기초잔액')
    BookSetup.objects.create(start_date=start_date, opening=e)
    return e


def stock_by_account():
    """재고 잔액을 재고 계정별로(18장): [(계정, 이름, 금액)]. 재고가 없는 계정도 0 으로 들어 있다."""
    from inventory.models import StockBalance
    from .rules import STOCK_ACC
    sums = dict(StockBalance.objects.values_list('item__stock_type').annotate(a=Sum('amount')).order_by())
    return [(acc, name, sums.get(t, 0)) for t, (acc, _, _, name) in STOCK_ACC.items()]


def book_start():
    s = BookSetup.objects.first()
    return s.start_date if s else None


def _payroll_opening(start_date, payable, withheld):
    """17장: 전환 전에 확정한 급여가 있으면, 아직 안 준 급여·안 낸 보험료와 세금을 사람이 확인해 넣게 한다.
    보험료·세금을 냈는지는 이 ERP 에 기록이 없어 자동으로 알 수 없다."""
    from payroll.confirm import check_before_books, unpaid_before
    check_before_books(start_date)
    unpaid = unpaid_before(start_date)
    if unpaid is None:                                   # 전환 전 급여가 없다
        return payable or 0, withheld or 0
    if payable is None or withheld is None:
        raise BusinessError(f'전환일 전에 확정한 급여가 있습니다(안 준 급여 {unpaid:,}원). 미지급금(payable)과 '
                            '예수금(withheld)의 기초잔액을 급여대장과 납부 내역을 보고 넣으세요. 없으면 0 을 넣습니다.')
    if payable < unpaid:
        raise BusinessError(f'미지급금 {payable:,}원이 아직 안 준 급여 {unpaid:,}원보다 적습니다.')
    return payable, withheld
