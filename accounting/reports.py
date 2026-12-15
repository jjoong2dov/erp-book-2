"""2권 13장: 대사·시산표·재무상태표·손익계산서.

이 책의 재무제표는 '제한된 예제'다. 감가상각·대손·미지급 비용 같은 결산 조정 분개가 빠져 있고,
계정도 부록 C 만큼뿐이다. 실제 결산·신고 자료는 회계 담당자·세무 대리인이 확인해야 한다.
"""
from django.db.models import Q, Sum

from common.services import BusinessError

from .models import Account, JournalLine
from .services import balance, book_start, stock_by_account


def trial_balance(start, end):
    """계정별 [기초, 기간 차변, 기간 대변, 기말]. 기초·기말은 차변 - 대변.
    19장: 계정마다 따로 세던 것을 한 번의 묶음 조회로 바꿨다(계정 26개면 조회 53번 → 2번)."""
    before, within = Q(entry__entry_date__lt=start), Q(entry__entry_date__gte=start)
    sums = {r['account']: r for r in JournalLine.objects.filter(entry__status='POSTED', entry__entry_date__lte=end)
            .values('account').annotate(od=Sum('debit', filter=before, default=0), oc=Sum('credit', filter=before, default=0),
                                        d=Sum('debit', filter=within, default=0), c=Sum('credit', filter=within, default=0))
            .order_by()}
    rows = []
    for a in Account.objects.order_by('code'):
        r = sums.get(a.pk)
        if r and (r['od'] or r['oc'] or r['d'] or r['c']):
            opening = r['od'] - r['oc']
            rows.append(dict(code=a.code, name=a.name, type=a.type, opening=opening, debit=r['d'], credit=r['c'],
                             closing=opening + r['d'] - r['c']))
    return rows


def income_statement(start, end):
    """수익 - 비용 = 당기순이익(기간)."""
    rev = exp = 0
    lines = []
    for r in trial_balance(start, end):
        if r['type'] == 'REV':
            amt = r['credit'] - r['debit']
            rev += amt
        elif r['type'] == 'EXP':
            amt = r['debit'] - r['credit']
            exp += amt
        else:
            continue
        lines.append((r['code'], r['name'], amt))
    return dict(lines=lines, revenue=rev, expense=exp, net=rev - exp)


def balance_sheet(as_of):
    """자산 = 부채 + 자본(+ 아직 이익잉여금으로 옮기지 않은 손익).
    거래처 계정은 거래처마다 부호를 보고 선수·선급으로 나눠 보인다(108 대변 = 선수금, 251 차변 = 선급금).
    조회를 한 번만 한다. 계정마다 따로 읽으면 그 사이 확정된 수금이 한쪽에만 잡혀 양쪽 합계가 달라질 수 있다."""
    ar = advance_recv = ap = advance_paid = pl = 0
    sums = {}
    for r in (JournalLine.objects.filter(entry__status='POSTED', entry__entry_date__lte=as_of)
              .values('account__code', 'account__name', 'account__type', 'partner')
              .annotate(b=Sum('debit') - Sum('credit')).order_by('account__code')):
        code, kind, b = r['account__code'], r['account__type'], r['b']
        if code == '108':
            ar, advance_recv = ar + max(b, 0), advance_recv + max(-b, 0)
        elif code == '251':
            advance_paid, ap = advance_paid + max(b, 0), ap + max(-b, 0)
        elif kind in ('REV', 'EXP'):
            pl -= b
        else:
            key = (kind, code, r['account__name'])
            sums[key] = sums.get(key, 0) + b
    pick = lambda want, sign: [(code, name, sign * b) for (kind, code, name), b in sums.items() if kind == want]
    assets = pick('ASSET', 1) + [('108', '외상매출금', ar), ('131*', '선급금(외상매입금 차변)', advance_paid)]
    liabs = pick('LIAB', -1) + [('251', '외상매입금', ap), ('259*', '선수금(외상매출금 대변)', advance_recv)]
    equity = pick('EQUITY', -1) + [('-', '아직 마감하지 않은 손익', pl)]
    total = lambda xs: sum(x[2] for x in xs)
    return dict(assets=[x for x in assets if x[2]], liabilities=[x for x in liabs if x[2]],
                equity=[x for x in equity if x[2]], total_assets=total(assets),
                total_liab_equity=total(liabs) + total(equity))


def reconcile_books():
    """보조원장 대사: 장부(분개) 금액과 업무 데이터 금액이 같은가. 다른 줄 목록을 돌려준다(비면 맞음).
    - 상품(146)·원재료(153)·제품(150) ↔ 그 종류 품목의 재고 잔액 합계
    - 외상매출금(108)·외상매입금(251) 거래처별 ↔ partner_balance
    업무 데이터는 '지금' 값이므로, 마감할 달의 거래가 모두 끝난 뒤(다음 달 거래 전)에 돌린다."""
    from finance.services import partner_balance
    from masters.models import Partner
    if book_start() is None:
        return []
    out = []
    for acc, name, stock in stock_by_account():
        if balance(acc) != stock:
            out.append((acc, name, balance(acc), stock))
    for code, name in (('108', '외상매출금'), ('251', '외상매입금')):
        agg = JournalLine.objects.filter(account__code=code, entry__status='POSTED', partner=None).aggregate(d=Sum('debit'), c=Sum('credit'))
        if agg['d'] or agg['c']:                    # 거래처별로만 견주면 거래처가 빈 줄을 놓친다
            out.append((code, f'{name}(거래처 없는 줄)', (agg['d'] or 0) - (agg['c'] or 0), 0))
    for p in Partner.objects.order_by('code'):
        b = partner_balance(p)
        if balance('108', partner=p) != b['receivable']:
            out.append(('108', p.name, balance('108', partner=p), b['receivable']))
        if -balance('251', partner=p) != b['payable']:
            out.append(('251', p.name, -balance('251', partner=p), b['payable']))
    return out


def check_before_close(yyyymm):
    """회계 마감 전 검사: 대사 차이가 없어야 한다."""
    diff = reconcile_books()
    if diff:
        first = diff[0]
        raise BusinessError(f'장부와 업무 데이터가 맞지 않아 마감할 수 없습니다: {first[0]} {first[1]} '
                            f'장부 {first[2]:,}원 / 업무 {first[3]:,}원 (차이 {len(diff)}건)')
