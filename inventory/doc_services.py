"""13장: 반품·재고 조정·실사."""
from decimal import ROUND_HALF_UP, Decimal

from django.db import connection, transaction

from common.money import won
from common.services import BusinessError, audit, next_doc_no

from .models import (AdjustmentLine, ReturnDoc, ReturnLine, StockAdjustment, StockBalance,
                     StockCount, StockCountLine, StockLedger)
from .services import ensure_not_counting, lock_balances, stock_in, stock_out


@transaction.atomic
def create_sales_return(partner, warehouse, day, lines, reason, user):
    """lines: [(shipment_line, qty), ...] 원출고 줄을 반드시 지정한다."""
    from sales.models import Shipment
    d = ReturnDoc.objects.create(doc_no=next_doc_no('SR', day), kind='SALES', partner=partner,
                                 warehouse=warehouse, return_date=day, reason=reason,
                                 created_by=user, updated_by=user)
    for sl, qty in lines:
        if sl.shipment.order.partner_id != partner.pk:
            raise BusinessError('다른 거래처의 출고입니다.')
        if not Shipment.objects.filter(pk=sl.shipment_id, status='CONFIRMED').exists():   # DB 에서 다시 읽는다
            raise BusinessError('확정된 출고만 반품할 수 있습니다.')
        ReturnLine.objects.create(doc=d, item_id=sl.item_id, shipment_line=sl, qty=qty,
                                  price=sl.order_line.price)
    return d


@transaction.atomic
def create_purchase_return(partner, warehouse, day, lines, reason, user):
    """lines: [(receipt_line, qty), ...]"""
    from purchase.models import Receipt
    d = ReturnDoc.objects.create(doc_no=next_doc_no('PR', day), kind='PURCHASE', partner=partner,
                                 warehouse=warehouse, return_date=day, reason=reason,
                                 created_by=user, updated_by=user)
    for rl, qty in lines:
        if rl.receipt.order.partner_id != partner.pk:
            raise BusinessError('다른 거래처의 입고입니다.')
        if not Receipt.objects.filter(pk=rl.receipt_id, status='CONFIRMED').exists():
            raise BusinessError('확정된 입고만 반품할 수 있습니다.')
        ReturnLine.objects.create(doc=d, item_id=rl.item_id, receipt_line=rl, qty=qty,
                                  price=rl.unit_cost)
    return d


def _return_vat(d, lines, src, key):
    """돌려줄 부가세(2권 12장). 반품마다 10%를 새로 버림 계산하면, 나눠서 전부 반품했을 때 1원씩 남는다.
    원래 전표의 세액을 '지금까지 돌아온 금액의 몫'으로 나눠, 다 돌아오면 세액도 정확히 0이 되게 한다."""
    from finance.models import TradeVoucher
    head, line_key, source = (('shipment_id', 'shipment_line', 'SHIPMENT') if d.kind == 'SALES'
                              else ('receipt_id', 'receipt_line', 'RECEIPT'))
    from .models import ReturnLine
    now = {}
    for l in lines:
        h = getattr(src[getattr(l, key)], head)
        now[h] = now.get(h, 0) + l.qty * l.price
    vat = 0
    # 같은 출고의 다른 줄을 동시에 반품하면 둘 다 '앞의 반품 없음'으로 본다 → 원래 전표로 줄을 세운 뒤에 센다
    for v0 in TradeVoucher.objects.select_for_update().filter(source_type=source, source_id__in=now).order_by('pk'):
        if v0.supply_amount == 0:
            continue
        h, amount = v0.source_id, now[v0.source_id]
        by_doc = {}
        for x in ReturnLine.objects.filter(**{f'{line_key}__{head}': h}, doc__status='CONFIRMED').exclude(doc=d):
            by_doc[x.doc_id] = by_doc.get(x.doc_id, 0) + x.qty * x.price
        share = lambda n: v0.vat * n // v0.supply_amount
        past = back = 0                      # 앞서 돌아온 금액과, 그때 실제로 돌려준 세액
        for rv in TradeVoucher.objects.filter(source_type='RETURN', source_id__in=by_doc).order_by('pk'):
            n = by_doc[rv.source_id]
            # 이 출고만 담은 반품이면 전표의 세액을 그대로 쓴다(1권 코드가 따로 버림해 적게 돌려준 것도 마지막에 맞는다)
            back += -rv.vat if rv.supply_amount == -n else share(past + n) - share(past)
            past += n
        vat += share(past + amount) - back
    return vat


@transaction.atomic
def confirm_return(doc_id, user):
    from purchase.models import ReceiptLine
    from sales.models import ShipmentLine
    d = ReturnDoc.objects.select_for_update().get(pk=doc_id)
    if d.status != 'DRAFT':
        raise BusinessError('이미 확정한 반품입니다.')
    from finance.services import ensure_period_open
    ensure_period_open(d.return_date)
    lines = list(d.lines.all())
    # 원문서 줄 잠그고 반품 가능 수량 확인
    if d.kind == 'SALES':
        src = {x.pk: x for x in ShipmentLine.objects.select_for_update()
               .filter(pk__in=sorted(l.shipment_line_id for l in lines)).order_by('pk')}
        key = 'shipment_line_id'
    else:
        src = {x.pk: x for x in ReceiptLine.objects.select_for_update()
               .filter(pk__in=sorted(l.receipt_line_id for l in lines)).order_by('pk')}
        key = 'receipt_line_id'
    done = {pk: o.returned_qty for pk, o in src.items()}   # 이 반품 전까지 돌아온 수량
    for l in lines:
        o = src[getattr(l, key)]
        if o.returned_qty + l.qty > o.qty:
            raise BusinessError(f'반품 가능 수량을 넘었습니다. (원래 {o.qty}, 이미 반품 {o.returned_qty}, 이번 {l.qty})')
        o.returned_qty += l.qty
        o.save(update_fields=['returned_qty'])
    balances = lock_balances([(l.item_id, d.warehouse_id) for l in lines])
    ensure_not_counting(d.warehouse_id)  # 잔액 행을 잡은 뒤에
    total = 0
    for l in lines:
        b, o = balances[(l.item_id, d.warehouse_id)], src[getattr(l, key)]
        if d.kind == 'SALES':
            # 판매 반품: 나갈 때의 원가(o.amount)를 수량 비율로 나눠 되돌린다. 누적 몫의 차이로
            # 계산하므로 여러 번 나눠 반품해도 전부 돌아오면 출고 원가와 1원도 다르지 않다.
            def share(n):
                return won(Decimal(o.amount) * n / o.qty)
            before = done[o.pk]
            done[o.pk] = before + l.qty
            amount = share(before + l.qty) - share(before)
            stock_in(b, l.qty, o.unit_cost, StockLedger.SALES_RET, l.pk, user, amount=amount)
            l.unit_cost, l.cost_amount = o.unit_cost, amount
        else:
            # 구매 반품: 들어올 때의 단가로 뺀다
            unit_cost, amount = stock_out(b, l.qty, StockLedger.PURCH_RET, l.pk, user,
                                          unit_cost=o.unit_cost)
            l.unit_cost, l.cost_amount = unit_cost, amount
        l.save(update_fields=['unit_cost', 'cost_amount'])
        total += l.qty * l.price
    d.status, d.total, d.updated_by = 'CONFIRMED', total, user
    d.save(update_fields=['status', 'total', 'updated_by', 'updated_at'])
    audit(user, 'CONFIRM', d, after={'doc_no': d.doc_no, 'total': total})
    from finance.services import make_voucher
    v = make_voucher('SALES' if d.kind == 'SALES' else 'PURCHASE', d.partner, d.return_date,
                     'RETURN', d.pk, -total, user, vat=-_return_vat(d, lines, src, key))
    from accounting.rules import on_return   # 2권 12장
    on_return(d, v, user)
    return d


@transaction.atomic
def adjust(warehouse, day, reason_code, lines, user, memo=''):
    """재고 조정 즉시 확정. lines: [(item, qty, unit_cost or None), ...]
    늘릴 때 단가를 안 주면 현재 평균 단가, 재고가 0이면 단가를 꼭 줘야 한다."""
    from finance.services import ensure_period_open
    ensure_period_open(day)
    return _adjust(warehouse, day, reason_code, lines, user, memo, check_count=True)


def _adjust(warehouse, day, reason_code, lines, user, memo, check_count=False):
    a = StockAdjustment.objects.create(doc_no=next_doc_no('AJ', day), warehouse=warehouse,
                                       adjust_date=day, reason_code=reason_code, memo=memo,
                                       status='CONFIRMED', created_by=user, updated_by=user)
    balances = lock_balances([(it.pk, warehouse.pk) for it, _, _ in lines])
    if check_count:
        ensure_not_counting(warehouse.pk)
    for item, qty, unit_cost in lines:
        b = balances[(item.pk, warehouse.pk)]
        line = AdjustmentLine.objects.create(adjustment=a, item=item, qty=qty)
        if qty > 0:
            cost = unit_cost if unit_cost is not None else b.avg_cost
            if b.qty == 0 and unit_cost is None:
                raise BusinessError(f'{item.name}: 재고가 0이라 단가를 직접 넣어야 합니다.')
            amount = stock_in(b, qty, cost, StockLedger.ADJUST, line.pk, user)
            line.unit_cost, line.amount = Decimal(cost), amount
        else:
            cost, amount = stock_out(b, -qty, StockLedger.ADJUST, line.pk, user)
            line.unit_cost, line.amount = cost, -amount
        line.save(update_fields=['unit_cost', 'amount'])
    audit(user, 'ADJUST', a, after={'doc_no': a.doc_no, 'reason': reason_code})
    from accounting.rules import on_adjust   # 2권 12장(실사 확정도 여기를 지난다)
    on_adjust(a, user)
    return a


@transaction.atomic
def open_count(warehouse, day, user):
    """실사 시작: 지금 장부 수량을 적어 두고, 이 창고 입출고를 막는다."""
    from finance.services import ensure_period_open
    ensure_period_open(day)              # 마감한 달로 시작하면 확정할 수 없어 창고가 계속 멈춘다
    # 이 창고의 잔액 행을 모두 잠근다. 진행 중인 입출고가 끝나기를 기다렸다가 장부 수량을 적고,
    # 실사가 확정되기 전에는 입출고가 잔액 행을 잡은 뒤 실사 중임을 보고 멈춘다.
    # 잔액 테이블 전체를 잠근다. 진행 중인 입출고(잔액 행 잠금·새 잔액 행 만들기)가 모두 끝나기를
    # 기다렸다가 새 행까지 포함해 장부를 적는다. 잠시 모든 창고의 입출고가 기다린다(10장 reconcile 과 같은 방법).
    with connection.cursor() as cur:
        cur.execute('LOCK TABLE inventory_stockbalance IN EXCLUSIVE MODE')
    pairs = list(StockBalance.objects.filter(warehouse=warehouse).values_list('item_id', 'warehouse_id'))
    balances = lock_balances(pairs)
    c = StockCount.objects.create(doc_no=next_doc_no('SC', day), warehouse=warehouse,
                                  count_date=day, created_by=user, updated_by=user)
    for (item_id, _), b in sorted(balances.items()):
        StockCountLine.objects.create(count=c, item_id=item_id, book_qty=b.qty)
    return c


@transaction.atomic
def confirm_count(count_id, user):
    """실사 확정: 센 수량과 장부 차이를 조정 문서 하나로 반영하고 입출고 제한을 푼다."""
    c = StockCount.objects.select_for_update().get(pk=count_id)
    if c.status != 'OPEN':
        raise BusinessError('이미 확정한 실사입니다.')
    from finance.services import ensure_period_open
    ensure_period_open(c.count_date)
    lines = list(c.lines.select_related('item'))
    if any(l.counted_qty is None for l in lines):
        raise BusinessError('세지 않은 품목이 있습니다.')
    diffs = [(l.item, l.counted_qty - l.book_qty, None) for l in lines if l.counted_qty != l.book_qty]
    if diffs:
        c.adjustment = _adjust(c.warehouse, c.count_date, 'COUNT', diffs, user, memo=c.doc_no)
    c.status, c.updated_by = 'CONFIRMED', user
    c.save(update_fields=['status', 'adjustment', 'updated_by', 'updated_at'])
    audit(user, 'CONFIRM', c, after={'doc_no': c.doc_no, 'diff_lines': len(diffs)})
    return c


@transaction.atomic
def cancel_count(count_id, user):
    """2권 13장: 잘못 시작한 실사를 버리고 입출고를 다시 연다. 재고는 바뀌지 않는다."""
    c = StockCount.objects.select_for_update().get(pk=count_id)
    if c.status != 'OPEN':
        raise BusinessError('진행 중인 실사만 취소합니다.')
    c.status, c.updated_by = 'CANCELED', user
    c.save(update_fields=['status', 'updated_by', 'updated_at'])
    audit(user, 'CANCEL', c, after={'doc_no': c.doc_no})
    return c


def check_before_close(yyyymm):
    """2권 13장: 업무 마감 전. 이달까지의 실사가 열려 있으면, 마감한 뒤에는 확정할 수 없어 창고가 계속 멈춘다."""
    for c in StockCount.objects.filter(status='OPEN').order_by('pk'):
        if c.count_date.strftime('%Y%m') <= yyyymm:
            raise BusinessError(f'진행 중인 재고 실사 {c.doc_no} 이(가) 있습니다. 확정하거나 취소한 뒤 마감하세요.')


# ---- 2권 9장: 창고 이동 ----

@transaction.atomic
def transfer(from_wh, to_wh, day, lines, user, memo=''):
    """즉시 이동. lines: [(item, qty), ...]
    - 두 창고의 잔액 행을 lock_balances 로 잠근다(늘 (품목, 창고) 순서 → 반대 방향 이동이 동시에 와도 교착 없음).
    - 보내는 창고에서 빠진 금액을 그대로 받는 창고에 넣는다(반올림 차이가 생기지 않게 amount 를 넘긴다).
    - 둘 중 한 창고라도 실사 중이면 거부."""
    from finance.services import ensure_period_open

    from .models import StockTransfer, TransferLine
    ensure_period_open(day)
    if from_wh.pk == to_wh.pk:
        raise BusinessError('같은 창고로는 옮길 수 없습니다.')
    if not to_wh.is_active:
        raise BusinessError('사용하지 않는 창고로는 옮길 수 없습니다.')
    if not lines:
        raise BusinessError('품목이 하나 이상 있어야 합니다.')
    # 잔액부터 잠근다. 문서 번호(next_doc_no)도 행 잠금이라, 번호를 먼저 받으면 모든 이동이 번호표에서
    # 한 줄로 서 버려 잠금 순서 문제가 가려진다. 순서는 lock_balances 가 정한다.
    balances = lock_balances([(it.pk, w.pk) for it, _ in lines for w in (from_wh, to_wh)])
    t = StockTransfer.objects.create(doc_no=next_doc_no('MV', day), from_wh=from_wh, to_wh=to_wh,
                                     transfer_date=day, memo=memo, created_by=user, updated_by=user)
    ensure_not_counting(from_wh.pk)
    ensure_not_counting(to_wh.pk)
    for item, qty in lines:
        tl = TransferLine.objects.create(transfer=t, item=item, qty=qty)
        cost, amount = stock_out(balances[(item.pk, from_wh.pk)], qty, StockLedger.MOVE_OUT, tl.pk, user)
        stock_in(balances[(item.pk, to_wh.pk)], qty, cost, StockLedger.MOVE_IN, tl.pk, user, amount=amount)
        tl.unit_cost, tl.amount = cost, amount
        tl.save(update_fields=['unit_cost', 'amount'])
    audit(user, 'TRANSFER', t, after={'doc_no': t.doc_no, 'lines': len(lines)})
    return t
