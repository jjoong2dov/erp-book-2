from django.db import transaction
from django.db.models import F

from common.services import BusinessError, audit, next_doc_no, use_request_key
from finance.services import ensure_period_open, make_voucher
from inventory.models import StockLedger
from masters.services import price_on
from inventory.services import ensure_not_counting, lock_balances, stock_out

from .models import SalesOrder, SalesOrderLine, Shipment, ShipmentLine


@transaction.atomic
def create_order(partner, order_date, lines, user, memo=''):
    """lines: [(item, qty, price), ...]"""
    if not lines:
        raise BusinessError('품목이 하나 이상 있어야 합니다.')
    if not partner.is_active or partner.type not in ('SELL', 'BOTH'):
        raise BusinessError('매출처로 쓸 수 없는 거래처입니다.')
    so = SalesOrder.objects.create(
        doc_no=next_doc_no('SO', order_date), partner=partner, partner_name=partner.name,
        order_date=order_date, memo=memo, created_by=user, updated_by=user,
        dept=user.department, dept_name=user.department.name if user.department_id else '')
    total = 0
    for no, (item, qty, price) in enumerate(lines, 1):
        if not item.is_active:
            raise BusinessError(f'사용 중지된 품목입니다: {item.code}')
        if price is None:  # 단가를 비우면 거래처별 단가(9장)를 쓴다
            price = price_on(partner, item, 'SELL', order_date)
            if price is None:
                raise BusinessError(f'{item.name}: 단가를 넣거나 거래처별 단가를 먼저 등록하세요.')
        SalesOrderLine.objects.create(order=so, line_no=no, item=item, item_name=item.name,
                                      unit_code=item.unit_code, qty=qty, price=price,
                                      amount=qty * price)
        total += qty * price
    so.total = total
    so.save(update_fields=['total'])
    audit(user, 'CREATE', so, after={'doc_no': so.doc_no, 'total': total})
    return so


def _change_status(so_id, allowed, new, user, action):
    """수주 상태는 여기서만 바꾼다(11장 발주의 _change_status 와 같은 규칙)."""
    so = SalesOrder.objects.select_for_update().get(pk=so_id)
    if so.status not in allowed:
        raise BusinessError(f'{so.get_status_display()} 상태에서는 할 수 없습니다.')
    before = so.status
    so.status, so.updated_by = new, user
    so.save(update_fields=['status', 'updated_by', 'updated_at'])
    audit(user, action, so, before={'status': before}, after={'status': new})
    return so


@transaction.atomic
def confirm_order(so_id, user):
    return _change_status(so_id, ['DRAFT'], 'CONFIRMED', user, 'CONFIRM')


@transaction.atomic
def cancel_order(so_id, user):
    """아직 출고가 하나도 확정되지 않은 수주만 취소한다. 출고된 뒤에는 반품으로."""
    so = SalesOrder.objects.select_for_update().get(pk=so_id)
    if so.lines.filter(shipped_qty__gt=0).exists():
        raise BusinessError('이미 출고한 수주는 취소할 수 없습니다. 반품으로 처리하세요.')
    return _change_status(so_id, ['DRAFT', 'CONFIRMED'], 'CANCELED', user, 'CANCEL')


@transaction.atomic
def create_shipment(so_id, warehouse, shipped_date, lines, user):
    """lines: [(order_line, qty), ...] 작성 상태. 원가는 확정 순간의 이동평균으로 정한다."""
    so = SalesOrder.objects.select_for_update().get(pk=so_id)
    if so.status != 'CONFIRMED':
        raise BusinessError('확정된 수주만 출고할 수 있습니다.')
    s = Shipment.objects.create(doc_no=next_doc_no('SH', shipped_date), order=so,
                                warehouse=warehouse, shipped_date=shipped_date,
                                created_by=user, updated_by=user)
    for ol, qty in lines:
        if ol.order_id != so.pk:
            raise BusinessError('다른 수주의 품목입니다.')
        ShipmentLine.objects.create(shipment=s, order_line=ol, item_id=ol.item_id, qty=qty,
                                    unit_cost=0, amount=0)
    return s


@transaction.atomic
def confirm_shipment(shipment_id, user, request_key=None):
    """출고 확정: 수주 출고 수량·재고(잠금)·원장·원가·감사 기록을 한 번에.
    두 사람이 마지막 재고를 동시에 출고하면 잔액 행 잠금 때문에 한 명은 기다렸다가
    줄어든 재고를 보고 실패한다."""
    use_request_key(request_key)
    s = Shipment.objects.select_for_update().get(pk=shipment_id)
    if s.status != 'DRAFT':
        raise BusinessError('이미 확정했거나 취소한 출고입니다.')
    # 수주도 잠그고 확인한다. 수주 취소(cancel_order)도 수주를 먼저 잠그므로 둘 중 하나만 이긴다.
    if SalesOrder.objects.select_for_update().get(pk=s.order_id).status != 'CONFIRMED':
        raise BusinessError('확정 상태의 수주만 출고할 수 있습니다(취소되었거나 이미 마감됨).')
    ensure_period_open(s.shipped_date)
    lines = list(s.lines.all())
    ol_ids = sorted(l.order_line_id for l in lines)
    ols = {o.pk: o for o in SalesOrderLine.objects.select_for_update().filter(pk__in=ol_ids).order_by('pk')}
    for l in lines:
        ol = ols[l.order_line_id]
        if ol.shipped_qty + l.qty > ol.qty:
            raise BusinessError(f'{ol.item_name}: 주문보다 많이 출고할 수 없습니다. '
                                f'(주문 {ol.qty}, 이미 출고 {ol.shipped_qty}, 이번 {l.qty})')
        ol.shipped_qty += l.qty
        ol.save(update_fields=['shipped_qty'])
    balances = lock_balances([(l.item_id, s.warehouse_id) for l in lines])
    # 잔액 행을 잡은 뒤에 실사 여부를 본다. 실사 시작도 잔액 행을 잠그므로 둘 중 하나가 먼저 끝난다.
    ensure_not_counting(s.warehouse_id)
    cost_total, sales_total = 0, 0
    for l in lines:
        unit_cost, amount = stock_out(balances[(l.item_id, s.warehouse_id)], l.qty,
                                      StockLedger.SHIP, l.pk, user)
        l.unit_cost, l.amount = unit_cost, amount
        l.save(update_fields=['unit_cost', 'amount'])
        cost_total += amount
        sales_total += l.qty * ols[l.order_line_id].price
    s.status, s.total, s.updated_by = 'CONFIRMED', cost_total, user
    s.save(update_fields=['status', 'total', 'updated_by', 'updated_at'])
    audit(user, 'CONFIRM', s, after={'doc_no': s.doc_no, 'cost_total': cost_total})
    v = make_voucher('SALES', s.order.partner, s.shipped_date, 'SHIPMENT', s.pk, sales_total, user)
    from accounting.rules import on_shipment   # 2권 12장
    on_shipment(s, v, user)
    so = s.order
    if not so.lines.filter(shipped_qty__lt=F('qty')).exists():
        _change_status(so.pk, ['CONFIRMED'], 'CLOSED', user, 'CLOSE')
    return s
