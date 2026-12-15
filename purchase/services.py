from django.db import transaction
from django.db.models import F

from common.services import BusinessError, audit, next_doc_no, use_request_key
from finance.services import ensure_period_open, make_voucher
from inventory.models import StockLedger
from masters.services import price_on
from inventory.services import ensure_not_counting, lock_balances, stock_in

from .models import PurchaseOrder, PurchaseOrderLine, Receipt, ReceiptLine


@transaction.atomic
def create_order(partner, order_date, lines, user, memo=''):
    """lines: [(item, qty, price), ...]"""
    if not lines:
        raise BusinessError('품목이 하나 이상 있어야 합니다.')
    if not partner.is_active or partner.type not in ('BUY', 'BOTH'):
        raise BusinessError('매입처로 쓸 수 없는 거래처입니다.')
    po = PurchaseOrder.objects.create(
        doc_no=next_doc_no('PO', order_date), partner=partner, partner_name=partner.name,
        order_date=order_date, memo=memo, created_by=user, updated_by=user,
        dept=user.department, dept_name=user.department.name if user.department_id else '')
    total = 0
    for no, (item, qty, price) in enumerate(lines, 1):
        if not item.is_active:
            raise BusinessError(f'사용 중지된 품목입니다: {item.code}')
        if price is None:  # 단가를 비우면 거래처별 단가(9장)를 쓴다
            price = price_on(partner, item, 'BUY', order_date)
            if price is None:
                raise BusinessError(f'{item.name}: 단가를 넣거나 거래처별 단가를 먼저 등록하세요.')
        PurchaseOrderLine.objects.create(order=po, line_no=no, item=item, item_name=item.name,
                                         unit_code=item.unit_code, qty=qty, price=price,
                                         amount=qty * price)
        total += qty * price
    po.total = total
    po.save(update_fields=['total'])
    audit(user, 'CREATE', po, after={'doc_no': po.doc_no, 'total': total})
    return po


def _change_status(po_id, allowed, new, user, action):
    po = PurchaseOrder.objects.select_for_update().get(pk=po_id)
    if po.status not in allowed:
        raise BusinessError(f'{po.get_status_display()} 상태에서는 할 수 없습니다.')
    before = po.status
    po.status, po.updated_by = new, user
    po.save(update_fields=['status', 'updated_by', 'updated_at'])
    audit(user, action, po, before={'status': before}, after={'status': new})
    return po


@transaction.atomic
def submit_order(po_id, user):
    return _change_status(po_id, ['DRAFT', 'REJECTED'], 'SUBMITTED', user, 'SUBMIT')


@transaction.atomic
def approve_order(po_id, user):
    """14장에서는 결재 완료가 이 함수를 부른다."""
    return _change_status(po_id, ['SUBMITTED'], 'APPROVED', user, 'APPROVE')


@transaction.atomic
def reject_order(po_id, user):
    return _change_status(po_id, ['SUBMITTED'], 'REJECTED', user, 'REJECT')


@transaction.atomic
def cancel_order(po_id, user):
    """작성·반려 상태의 발주만 취소한다. 확정된 발주는 거래처에 이미 보냈으므로 취소하지 않는다."""
    po = _change_status(po_id, ['DRAFT', 'REJECTED'], 'CANCELED', user, 'CANCEL')
    from .request_services import release_request_qty   # 2권 8장: 요청에서 온 수량 되돌리기
    release_request_qty(po)
    return po


@transaction.atomic
def recall_order(po_id, user):
    """14장: 결재 회수 → 다시 작성 상태로."""
    return _change_status(po_id, ['SUBMITTED'], 'DRAFT', user, 'RECALL')


@transaction.atomic
def create_receipt(po_id, warehouse, received_date, lines, user):
    """lines: [(order_line, qty), ...] 작성 상태로 만든다. 재고는 확정 때 움직인다."""
    po = PurchaseOrder.objects.select_for_update().get(pk=po_id)
    if po.status != 'APPROVED':
        raise BusinessError('확정된 발주만 입고할 수 있습니다.')
    r = Receipt.objects.create(doc_no=next_doc_no('RC', received_date), order=po,
                               warehouse=warehouse, received_date=received_date,
                               created_by=user, updated_by=user)
    total = 0
    for ol, qty in lines:
        if ol.order_id != po.pk:
            raise BusinessError('다른 발주의 품목입니다.')
        ReceiptLine.objects.create(receipt=r, order_line=ol, item_id=ol.item_id, qty=qty,
                                   unit_cost=ol.price, amount=qty * ol.price)
        total += qty * ol.price
    r.total = total
    r.save(update_fields=['total'])
    return r


@transaction.atomic
def confirm_receipt(receipt_id, user, request_key=None):
    """입고 확정: 입고 문서·발주 받은 수량·재고 원장·재고 잔액·감사 기록을 한 번에.
    하나라도 실패하면 전부 되돌린다."""
    use_request_key(request_key)
    r = Receipt.objects.select_for_update().get(pk=receipt_id)
    if r.status != 'DRAFT':
        raise BusinessError('이미 확정했거나 취소한 입고입니다.')
    # 발주도 먼저 잠근다. 같은 발주의 마지막 입고 두 건이 동시에 확정돼도 한 건씩 차례로
    # '모두 받았나'를 판단하므로 마감을 놓치지 않는다(수주·출고도 같은 방식).
    PurchaseOrder.objects.select_for_update().get(pk=r.order_id)
    ensure_period_open(r.received_date)
    lines = list(r.lines.select_related('order_line'))
    # 발주 품목 줄을 잠그고 남은 수량 확인
    ol_ids = sorted(l.order_line_id for l in lines)
    ols = {o.pk: o for o in PurchaseOrderLine.objects.select_for_update().filter(pk__in=ol_ids).order_by('pk')}
    for l in lines:
        ol = ols[l.order_line_id]
        if ol.received_qty + l.qty > ol.qty:
            raise BusinessError(f'{ol.item_name}: 발주보다 많이 입고할 수 없습니다. '
                                f'(발주 {ol.qty}, 이미 입고 {ol.received_qty}, 이번 {l.qty})')
        ol.received_qty += l.qty
        ol.save(update_fields=['received_qty'])
    balances = lock_balances([(l.item_id, r.warehouse_id) for l in lines])
    # 잔액 행을 잡은 뒤에 실사 여부를 본다. 실사 시작도 잔액 행을 잠그므로 둘 중 하나가 먼저 끝난다.
    ensure_not_counting(r.warehouse_id)
    for l in lines:
        stock_in(balances[(l.item_id, r.warehouse_id)], l.qty, l.unit_cost,
                 StockLedger.RECEIPT, l.pk, user)
    r.status, r.updated_by = 'CONFIRMED', user
    r.save(update_fields=['status', 'updated_by', 'updated_at'])
    audit(user, 'CONFIRM', r, after={'doc_no': r.doc_no, 'total': r.total})
    v = make_voucher('PURCHASE', r.order.partner, r.received_date, 'RECEIPT', r.pk, r.total, user)
    from accounting.rules import on_receipt   # 2권 12장: 회계 전환 뒤면 분개도 같은 트랜잭션에서
    on_receipt(r, v, user)
    # 모두 받았으면 발주 마감
    po = r.order
    if not po.lines.filter(received_qty__lt=F('qty')).exists():
        _change_status(po.pk, ['APPROVED'], 'CLOSED', user, 'CLOSE')
    return r

