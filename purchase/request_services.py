"""2권 8장: 구매 요청 → 결재 → 발주 전환."""
from django.db import transaction

from common.services import BusinessError, audit, next_doc_no

from . import services as ps
from .models import PurchaseOrderLine, PurchaseRequest, PurchaseRequestLine


@transaction.atomic
def create_request(day, lines, user, need_by=None, memo=''):
    """lines: [(item, qty, est_price), ...]"""
    if not lines:
        raise BusinessError('품목이 하나 이상 있어야 합니다.')
    r = PurchaseRequest.objects.create(doc_no=next_doc_no('PR', day), request_date=day, need_by=need_by, memo=memo,
                                       created_by=user, updated_by=user, dept=user.department,
                                       dept_name=user.department.name if user.department_id else '')
    total = 0
    for no, (item, qty, est) in enumerate(lines, 1):
        if not item.is_active:
            raise BusinessError(f'사용 중지된 품목입니다: {item.code}')
        PurchaseRequestLine.objects.create(request=r, line_no=no, item=item, item_name=item.name, qty=qty,
                                           est_price=est)
        total += qty * est
    r.est_total = total
    r.save(update_fields=['est_total'])
    audit(user, 'CREATE', r, after={'doc_no': r.doc_no, 'est_total': total})
    return r


def _change(pk, allowed, new, user, action):
    r = PurchaseRequest.objects.select_for_update().get(pk=pk)
    if r.status not in allowed:
        raise BusinessError(f'{r.get_status_display()} 상태에서는 할 수 없습니다.')
    before = r.status
    r.status, r.updated_by = new, user
    r.save(update_fields=['status', 'updated_by', 'updated_at'])
    audit(user, action, r, before={'status': before}, after={'status': new})
    return r


def submit_request(pk, user):
    return _change(pk, ['DRAFT', 'REJECTED'], 'SUBMITTED', user, 'SUBMIT')


def approve_request(pk, user):
    return _change(pk, ['SUBMITTED'], 'APPROVED', user, 'APPROVE')


def reject_request(pk, user):
    return _change(pk, ['SUBMITTED'], 'REJECTED', user, 'REJECT')


def recall_request(pk, user):
    return _change(pk, ['SUBMITTED'], 'DRAFT', user, 'RECALL')


@transaction.atomic
def convert_to_order(request_id, partner, picks, user, order_date):
    """승인된 요청의 일부·전부를 발주로. picks: [(요청 줄, 수량, 단가), ...]
    두 구매 담당이 같은 요청을 동시에 바꾸면, 요청 행 잠금으로 한 사람씩 처리되어 남은 수량을 넘지 못한다."""
    r = PurchaseRequest.objects.select_for_update().get(pk=request_id)
    if r.status != 'APPROVED':
        raise BusinessError(f'{r.get_status_display()} 상태의 요청은 발주로 바꿀 수 없습니다.')
    if not picks:
        raise BusinessError('발주할 줄을 고르세요.')
    lines = {l.pk: l for l in PurchaseRequestLine.objects.select_for_update().filter(request=r).order_by('pk')}
    for rl, qty, _ in picks:
        cur = lines.get(rl.pk)
        if cur is None:
            raise BusinessError('이 요청의 줄이 아닙니다.')
        if qty <= 0 or qty > cur.remaining:
            raise BusinessError(f'{cur.item_name}: 남은 요청 수량({cur.remaining})을 넘습니다.')
    po = ps.create_order(partner, order_date, [(lines[rl.pk].item, qty, price) for rl, qty, price in picks], user,
                         memo=f'구매 요청 {r.doc_no}')
    for pol, (rl, qty, _) in zip(po.lines.order_by('line_no'), picks):
        pol.request_line = lines[rl.pk]
        pol.save(update_fields=['request_line'])
        lines[rl.pk].ordered_qty += qty
        lines[rl.pk].save(update_fields=['ordered_qty'])
    if all(l.remaining == 0 for l in lines.values()):
        r.status = 'CLOSED'
        r.save(update_fields=['status', 'updated_at'])
    audit(user, 'CONVERT', r, after={'po': po.doc_no})
    return po


def release_request_qty(po):
    """발주를 취소하면 그 발주가 가져간 요청 수량을 되돌린다(purchase.services.cancel_order 가 부른다)."""
    pols = list(PurchaseOrderLine.objects.filter(order=po, request_line__isnull=False))
    if not pols:
        return
    reqs = {pol.request_line.request_id for pol in pols}
    for r in PurchaseRequest.objects.select_for_update().filter(pk__in=reqs).order_by('pk'):
        if r.status == 'CLOSED':
            r.status = 'APPROVED'
            r.save(update_fields=['status', 'updated_at'])
    for pol in pols:
        rl = PurchaseRequestLine.objects.select_for_update().get(pk=pol.request_line_id)
        rl.ordered_qty -= pol.qty
        rl.save(update_fields=['ordered_qty'])
