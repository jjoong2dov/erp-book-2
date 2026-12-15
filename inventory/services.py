from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone

from common.money import won
from common.services import BusinessError

from .models import StockBalance, StockLedger

FOUR = Decimal('0.0001')


def lock_balances(pairs):
    """(item_id, warehouse_id) 목록의 잔액 행을 잠근다.
    없는 행은 먼저 만들고, 교착을 피하려고 늘 같은 순서(item, warehouse)로 잠근다."""
    pairs = sorted(set(pairs))
    for item_id, wh_id in pairs:
        StockBalance.objects.get_or_create(item_id=item_id, warehouse_id=wh_id)
    locked = {}
    for item_id, wh_id in pairs:
        b = StockBalance.objects.select_for_update().get(item_id=item_id, warehouse_id=wh_id)
        locked[(item_id, wh_id)] = b
    return locked


def _write(balance, qty, amount, unit_cost, source_type, source_line_id, user, moved_at):
    StockLedger.objects.create(
        item_id=balance.item_id, warehouse_id=balance.warehouse_id,
        moved_at=moved_at or timezone.now(), qty=qty, unit_cost=unit_cost, amount=amount,
        balance_qty=balance.qty, balance_amount=balance.amount,
        source_type=source_type, source_line_id=source_line_id, created_by=user)


def stock_in(balance, qty, unit_cost, source_type, source_line_id, user, moved_at=None, amount=None):
    """들어옴: 금액을 더하고 이동평균 단가를 다시 계산. balance 는 잠긴 행이어야 한다.
    판매 반품처럼 들어올 금액이 정해져 있으면 amount 로 넘긴다(13장)."""
    if qty <= 0:
        raise BusinessError('입고 수량은 0보다 커야 합니다.')
    unit_cost = Decimal(unit_cost)
    if amount is None:
        amount = won(unit_cost * qty)
    balance.qty += qty
    balance.amount += amount
    balance.avg_cost = (Decimal(balance.amount) / balance.qty).quantize(FOUR, ROUND_HALF_UP)
    balance.save(update_fields=['qty', 'amount', 'avg_cost'])
    _write(balance, qty, amount, unit_cost, source_type, source_line_id, user, moved_at)
    return amount


def ensure_not_counting(warehouse_id):
    from .models import StockCount
    if StockCount.objects.filter(warehouse_id=warehouse_id, status='OPEN').exists():
        raise BusinessError('재고 실사 중인 창고입니다. 실사를 확정한 뒤 처리하세요.')


def stock_out(balance, qty, source_type, source_line_id, user, moved_at=None, unit_cost=None):
    """나감: 현재 이동평균 단가로 원가를 계산. 재고보다 많이 나갈 수 없다.
    마지막 남은 수량이 모두 나가면 남은 금액을 통째로 빼서 원 단위 찌꺼기를 남기지 않는다."""
    if qty <= 0:
        raise BusinessError('출고 수량은 0보다 커야 합니다.')
    if qty > balance.qty:
        raise BusinessError(f'재고가 부족합니다. (현재 {balance.qty}, 요청 {qty})')
    # 구매 반품처럼 원래 들어온 단가로 빼야 할 때는 unit_cost 를 넘긴다
    unit_cost = balance.avg_cost if unit_cost is None else Decimal(unit_cost)
    if qty == balance.qty:
        amount = balance.amount
    else:
        amount = won(unit_cost * qty)
    amount = min(amount, balance.amount)  # 금액이 음수로 가지 않게
    balance.qty -= qty
    balance.amount -= amount
    balance.avg_cost = (Decimal(0) if balance.qty == 0 else
                        (Decimal(balance.amount) / balance.qty).quantize(FOUR, ROUND_HALF_UP))
    balance.save(update_fields=['qty', 'amount', 'avg_cost'])
    _write(balance, -qty, -amount, unit_cost, source_type, source_line_id, user, moved_at)
    return unit_cost, amount


def post_openings(user, only=None):
    """기초 재고 반영. 아직 반영하지 않은 기초 재고를 원장에 한 줄씩 넣는다.
    only: 반영할 기초 재고의 id 목록(2권 19장 업로드는 그 파일의 것만). 비우면 모두.
    트랜잭션 안에서 부른다(관리 명령 post_openings 참고)."""
    from accounting.services import book_start
    from finance.services import ensure_period_open

    from .models import StockOpening
    ensure_period_open(timezone.localdate())          # 2권 11장: 회계 전환과 줄을 선다. 잠근 뒤에 전환했는지 본다
    if book_start() is not None:
        raise BusinessError('회계를 시작한 뒤에는 기초 재고를 넣을 수 없습니다. 재고 조정을 쓰세요.')
    rows = StockOpening.objects.select_for_update().filter(posted=False)
    rows = list((rows if only is None else rows.filter(pk__in=only)).order_by('pk'))
    balances = lock_balances([(o.item_id, o.warehouse_id) for o in rows])
    for wh in sorted({o.warehouse_id for o in rows}):
        ensure_not_counting(wh)
    for o in rows:
        b = balances[(o.item_id, o.warehouse_id)]
        if StockLedger.objects.filter(item_id=o.item_id, warehouse_id=o.warehouse_id).exists():
            raise BusinessError(f'{o.item} 은(는) 이미 거래가 있어 기초 재고를 넣을 수 없습니다. 재고 조정을 쓰세요.')
        stock_in(b, o.qty, o.unit_cost, StockLedger.OPEN, o.pk, user)
        o.posted = True
        o.save(update_fields=['posted'])
    return len(rows)


def reconcile(fix=False):
    """원장 합계와 잔액이 같은지 대사한다. 다르면 목록을 돌려준다.
    fix=True 면 잔액을 원장 합계로 다시 만든다. 트랜잭션 안에서 부른다."""
    from django.db import connection
    from django.db.models import Sum
    if fix:
        # 잔액 테이블 전체를 잠가 입출고(잔액 행 잠금·새 잔액 행)를 모두 기다리게 한 뒤에 원장을 센다.
        # 원장을 먼저 세고 나중에 잠그면, 그 사이 확정된 입출고를 옛 합계로 덮어쓸 수 있다.
        with connection.cursor() as c:
            c.execute('LOCK TABLE inventory_stockbalance IN EXCLUSIVE MODE')
    sums = {(r['item_id'], r['warehouse_id']): (r['q'], r['a']) for r in
            StockLedger.objects.values('item_id', 'warehouse_id').annotate(q=Sum('qty'), a=Sum('amount'))}
    diffs = []
    seen = set()
    for b in StockBalance.objects.order_by('item_id', 'warehouse_id'):
        key = (b.item_id, b.warehouse_id)
        seen.add(key)
        q, a = sums.get(key, (0, 0))
        avg = Decimal(0) if q == 0 else (Decimal(a) / q).quantize(FOUR, ROUND_HALF_UP)
        if (b.qty, b.amount) != (q, a) or b.avg_cost != avg:
            diffs.append((key, (b.qty, b.amount), (q, a)))
            if fix:
                b.qty, b.amount, b.avg_cost = q, a, avg
                b.save(update_fields=['qty', 'amount', 'avg_cost'])
    for key in sorted(set(sums) - seen):        # 원장은 있는데 잔액 행이 없는 경우
        q, a = sums[key]
        diffs.append((key, None, (q, a)))
        if fix:
            StockBalance.objects.create(item_id=key[0], warehouse_id=key[1], qty=q, amount=a,
                                        avg_cost=Decimal(0) if q == 0 else
                                        (Decimal(a) / q).quantize(FOUR, ROUND_HALF_UP))
    return diffs
