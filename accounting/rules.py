"""2권 12장: 업무 문서가 확정될 때 분개를 만든다(분개 규칙 표 = 부록 B).

- 회계 전환일(BookSetup) 전 날짜의 거래나, 아직 전환하지 않았으면 아무것도 하지 않는다.
- 원천 문서 하나에 분개 한 장(source_type, source_id 유일 제약 uq_je_source).
- 거래처 채권·채무는 외상매출금(108)·외상매입금(251) 한 계정에서 더하고 뺀다. 미리 받은 돈은 108 이 대변으로
  남는 모습이 되고, 재무상태표를 만들 때 선수금으로 나눠 보인다(13장). 배분·배분 취소는 분개가 없다.
- 창고 이동은 같은 '상품' 계정 안에서 움직이므로 분개가 없다.
- 재고 계정은 품목의 재고 종류를 따른다: 상품 146, 원재료 153, 제품 150(18장).
- 재고 금액은 원장(StockLedger)에 실제로 적힌 금액을 쓴다 → 13장에서 재고 계정과 원장이 1원까지 맞는다.
"""
from django.db.models import Sum

from inventory.models import StockLedger

from .services import book_start, create_entry


def _on(day):
    start = book_start()
    return start is not None and day >= start


# 18장: 재고 종류별 (재고 계정, 매출 계정, 매출원가 계정, 이름). 원재료를 그대로 팔면 상품 매출로 적는다(예제 회사).
STOCK_ACC = {'GOODS': ('146', '401', '451', '상품'), 'MATERIAL': ('153', '401', '451', '원재료'),
             'PRODUCT': ('150', '404', '455', '제품')}


def _ledger(source_type, line_ids):
    """원장 금액을 재고 종류별로: [(종류, 금액)]"""
    return list(StockLedger.objects.filter(source_type=source_type, source_line_id__in=list(line_ids))
                .values_list('item__stock_type').annotate(a=Sum('amount')).order_by('item__stock_type'))


def _stock(rows, memo):
    """재고 계정 줄. 금액이 양수면 차변(늘어남), 음수면 대변(줄어듦)."""
    return [_side(STOCK_ACC[t][0], a, f'{STOCK_ACC[t][3]} {memo}') for t, a in rows]


def _cost(rows, memo):
    """매출원가 줄: 재고가 줄어든 만큼 차변."""
    return [_side(STOCK_ACC[t][2], -a, memo) for t, a in rows]


def _sales(pairs, supply):
    """매출액(supply)을 품목 종류별 매출 계정으로 나눈다. pairs: [(종류, 금액)]. 반품은 음수."""
    by = {}
    for t, a in pairs:
        by[STOCK_ACC[t][1]] = by.get(STOCK_ACC[t][1], 0) + a
    assert sum(by.values()) == supply
    return [_side(acc, -a, '매출') for acc, a in sorted(by.items())]


def _post(source_type, source_id, day, lines, user, memo, plug='451'):
    """0원 줄은 빼고, 차대가 안 맞는 만큼(원 단위 차이)은 plug 계정으로 맞춘다."""
    lines = [l for l in lines if l[1] or l[2]]
    diff = sum(l[1] for l in lines) - sum(l[2] for l in lines)
    if diff > 0:
        lines.append((plug, 0, diff, None, '원가 차이'))
    elif diff < 0:
        lines.append((plug, -diff, 0, None, '원가 차이'))
    if not lines:
        return None
    return create_entry(day, lines, user, source_type=source_type, source_id=source_id, memo=memo)


def on_receipt(r, v, user):
    if not _on(r.received_date):
        return None
    return _post('RECEIPT', r.pk, r.received_date, [
        *_stock(_ledger(StockLedger.RECEIPT, r.lines.values_list('pk', flat=True)), '입고'),
        ('135', v.vat, 0, None, '매입 부가세'),
        ('251', 0, v.total, v.partner, '외상 매입'),
    ], user, f'입고 {r.doc_no}')


def on_shipment(s, v, user):
    if not _on(s.shipped_date):
        return None
    out = _ledger(StockLedger.SHIP, s.lines.values_list('pk', flat=True))
    sold = [(l.item.stock_type, l.qty * l.order_line.price) for l in s.lines.select_related('item', 'order_line')]
    return _post('SHIPMENT', s.pk, s.shipped_date, [
        ('108', v.total, 0, v.partner, '외상 매출'),
        *_sales(sold, v.supply_amount),
        ('255', 0, v.vat, None, '매출 부가세'),
        *_cost(out, '매출 원가'),
        *_stock(out, '출고'),
    ], user, f'출고 {s.doc_no}')


def on_return(d, v, user):
    if not _on(d.return_date):
        return None
    ids = d.lines.values_list('pk', flat=True)
    if d.kind == 'SALES':        # v.total 은 음수
        back = _ledger(StockLedger.SALES_RET, ids)
        sold = [(l.item.stock_type, -l.qty * l.price) for l in d.lines.select_related('item')]
        lines = [*_sales(sold, v.supply_amount), ('255', -v.vat, 0, None, '매출 부가세 취소'),
                 ('108', 0, -v.total, v.partner, '외상 매출 감소'),
                 *_stock(back, '반품 재입고'), *_cost(back, '매출 원가 취소')]
    else:
        out = _ledger(StockLedger.PURCH_RET, ids)
        lines = [('251', -v.total, 0, v.partner, '외상 매입 감소'), ('135', 0, -v.vat, None, '매입 부가세 취소'),
                 *_stock(out, '반품 출고')]
    return _post('RETURN', d.pk, d.return_date, lines, user, f'반품 {d.doc_no}')


def on_adjust(a, user):
    if not _on(a.adjust_date):
        return None
    lines = []
    # 늘어난 줄과 줄어든 줄을 따로 더한다. 합쳐 버리면 1만 원 분실과 1만 원 발견이 서로 지워진다
    for part in (a.lines.filter(amount__gt=0), a.lines.filter(amount__lt=0)):
        for t, amt in part.values_list('item__stock_type').annotate(a=Sum('amount')).order_by('item__stock_type'):
            lines += _stock([(t, amt)], '재고 조정')
            lines.append(_side('907' if amt > 0 else '959', -amt, a.reason_code))
    return _post('ADJUST', a.pk, a.adjust_date, lines, user, f'재고 조정 {a.doc_no}')


def on_payment(p, user, expense_account=None):
    if not _on(p.paid_date):
        return None
    if p.purpose == 'EXPENSE':
        lines = [(expense_account or '830', p.amount, 0, None, p.memo[:100]), ('103', 0, p.amount, None, '지출')]
    elif p.purpose == 'REFUND':
        lines = ([('108', p.amount, 0, p.partner, '선수금 환급'), ('103', 0, p.amount, None, '')] if p.kind == 'OUT'
                 else [('103', p.amount, 0, None, ''), ('251', 0, p.amount, p.partner, '선급금 회수')])
    elif p.kind == 'IN':
        lines = [('103', p.amount, 0, None, '수금'), ('108', 0, p.amount, p.partner, '외상 매출 회수')]
    else:
        lines = [('251', p.amount, 0, p.partner, '외상 매입 지급'), ('103', 0, p.amount, None, '지급')]
    return _post('PAYMENT', p.pk, p.paid_date, lines, user, f'결제 {p.doc_no}', plug='103')


# ---- 2권 17장: 급여 ----

def _side(code, amount, memo):
    """비용·자산 쪽(차변)이 양수. 음수면 반대편에 적는다(연말정산 환급, 정정 급여의 감소분)."""
    return (code, amount, 0, None, memo) if amount >= 0 else (code, 0, -amount, None, memo)


def on_payroll(run, day, user):
    """급여 확정: 비용은 일한 달에. 직원 공제는 예수금, 줄 돈과 회사 부담 보험료는 미지급금."""
    if not _on(day):
        return None
    by = {c: a for c, a in run.lines.values_list('item__code').annotate(a=Sum('amount')).order_by()}
    kind = {k: a for k, a in run.lines.values_list('item__kind').annotate(a=Sum('amount')).order_by()}
    earn, deduct, firm = kind.get('EARN', 0), kind.get('DEDUCT', 0), kind.get('FIRM', 0)
    nps = by.get('F_NPS', 0)
    lines = [_side('801', earn, '급여'), _side('817', nps, '국민연금 회사 부담'),
             _side('811', firm - nps, '건강·장기요양·고용보험 회사 부담'),
             _side('254', -deduct, '직원 공제'), _side('253', -(earn - deduct), '줄 급여'),
             _side('253', -firm, '회사 부담 보험료')]
    lines = [l for l in lines if l[1] or l[2]]
    if not lines:                  # 한 사람 +10만, 다른 사람 -10만인 정정: 명세서는 나가도 장부에 적을 것은 없다
        return None
    return create_entry(day, lines, user, source_type='PAYROLL', source_id=run.pk, memo=f'급여 {run.yyyymm}')


def on_payout(p, user):
    if not _on(p.paid_date):
        return None
    memo = '급여 지급' if p.amount > 0 else '급여 회수'
    return create_entry(p.paid_date, [_side('253', p.amount, memo), _side('103', -p.amount, memo)],
                        user, source_type='PAYOUT', source_id=p.pk, memo=f'급여 지급 {p.run.yyyymm}')


# ---- 2권 18장: 조립 ----

def on_assembly(o, user):
    """자재 원가가 그대로 완성품 원가로 옮겨 간다(노무비·경비는 넣지 않는 예제)."""
    if not _on(o.work_date):
        return None
    return _post('ASSEMBLY', o.pk, o.work_date, [
        *_stock(_ledger(StockLedger.ASM_IN, [o.pk]), '조립 완성'),
        *_stock(_ledger(StockLedger.ASM_OUT, o.lines.values_list('pk', flat=True)), '조립 투입'),
    ], user, f'조립 {o.doc_no}')
