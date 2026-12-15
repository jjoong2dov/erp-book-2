"""2권 18장: BOM 과 조립.

- 한 단계만: 자재 자리에 '만드는 품목(제품)'을 넣을 수 없다. 그래서 돌고 도는 구성도 생기지 않는다.
- 일괄 조립: 지시 수량을 한 번에 전부 만든다(부분 완성·불량은 범위 밖).
- 완성품 원가 = 투입한 자재 원가의 합. 자재비만 모으는 예제라 인건비·전기료는 들어 있지 않다.
"""
from decimal import Decimal

from django.db import transaction
from django.db.models import Max

from common.services import BusinessError, audit, next_doc_no

from .models import AssemblyLine, AssemblyOrder, Bom, BomLine, StockBalance, StockLedger
from .services import ensure_not_counting, lock_balances, stock_in, stock_out


@transaction.atomic
def save_bom(product, lines, user):
    """새 버전을 만들고 이전 버전은 닫는다. lines: [(자재 품목, 완성품 1개에 드는 수량)]"""
    from masters.models import Item
    # 제품과 자재를 번호 순서로 잠그고 재고 종류를 다시 읽는다: 같은 제품의 버전 번호를 줄 세우고,
    # 저장하는 사이 다른 사람이 자재의 종류를 제품으로 바꾸는 일을 막는다
    now = {i.pk: i for i in Item.objects.select_for_update().filter(
        pk__in=[product.pk, *(c.pk for c, _ in lines)]).order_by('pk')}
    product, lines = now[product.pk], [(now[c.pk], q) for c, q in lines]
    if product.stock_type != 'PRODUCT':
        raise BusinessError(f'{product} 은(는) 제품이 아닙니다. 품목의 재고 종류를 먼저 정하세요.')
    if not lines:
        raise BusinessError('자재가 하나 이상 있어야 합니다.')
    if len({c.pk for c, _ in lines}) != len(lines):
        raise BusinessError('같은 자재가 두 줄에 있습니다.')
    for c, qty in lines:
        if c.stock_type == 'PRODUCT':
            raise BusinessError(f'{c} 은(는) 제품이라 자재로 넣을 수 없습니다(한 단계 BOM).')
        if qty <= 0:
            raise BusinessError('자재 수량은 0보다 커야 합니다.')
    Bom.objects.filter(product=product, is_active=True).update(is_active=False)
    v = (Bom.objects.filter(product=product).aggregate(m=Max('version'))['m'] or 0) + 1
    b = Bom.objects.create(product=product, version=v, created_by=user, updated_by=user)
    BomLine.objects.bulk_create([BomLine(bom=b, component=c, qty=q) for c, q in lines])
    audit(user, 'CREATE', b, after={'product': product.code, 'version': v, 'lines': len(lines)})
    return b


def requirement(bom, qty, warehouse):
    """자재 소요: [(자재, 필요 수량, 지금 재고, 모자라는 수량)]"""
    have = dict(StockBalance.objects.filter(warehouse=warehouse, item__in=bom.lines.values('component'))
                .values_list('item_id', 'qty'))
    return [(l.component, l.qty * qty, have.get(l.component_id, 0), max(l.qty * qty - have.get(l.component_id, 0), 0))
            for l in bom.lines.select_related('component').order_by('component__code')]


@transaction.atomic
def create_assembly(product, qty, warehouse, day, user):
    bom = Bom.objects.filter(product=product, is_active=True).first()
    if bom is None:
        raise BusinessError(f'{product} 의 BOM 이 없습니다.')
    if qty <= 0:
        raise BusinessError('만들 수량은 0보다 커야 합니다.')
    if not warehouse.is_active:
        raise BusinessError('사용하지 않는 창고입니다.')
    o = AssemblyOrder.objects.create(doc_no=next_doc_no('AS', day), bom=bom, warehouse=warehouse, qty=qty,
                                     work_date=day, created_by=user, updated_by=user)
    audit(user, 'CREATE', o, after={'doc_no': o.doc_no, 'qty': qty})
    return o


@transaction.atomic
def complete_assembly(order_id, user):
    """자재 출고 + 완성품 입고 + 분개를 한 트랜잭션으로. 하나라도 모자라면 아무것도 바뀌지 않는다."""
    from accounting.rules import on_assembly
    from finance.services import ensure_period_open
    o = AssemblyOrder.objects.select_for_update().get(pk=order_id)
    if o.status != AssemblyOrder.DRAFT:
        raise BusinessError(f'{o.get_status_display()} 상태의 조립 지시입니다.')
    ensure_period_open(o.work_date)
    product, wh = o.bom.product, o.warehouse_id
    bom_lines = list(o.bom.lines.select_related('component').order_by('component_id'))
    balances = lock_balances([(l.component_id, wh) for l in bom_lines] + [(product.pk, wh)])
    ensure_not_counting(wh)
    short = [f'{l.component.name} {l.qty * o.qty - balances[(l.component_id, wh)].qty}개' for l in bom_lines
             if balances[(l.component_id, wh)].qty < l.qty * o.qty]
    if short:
        raise BusinessError('자재가 모자랍니다: ' + ', '.join(short))      # 모자란 것을 한 번에 다 알려 준다
    total = 0
    for l in bom_lines:
        al = AssemblyLine.objects.create(order=o, component=l.component, qty=l.qty * o.qty)
        al.unit_cost, al.amount = stock_out(balances[(l.component_id, wh)], al.qty, StockLedger.ASM_OUT, al.pk, user)
        al.save(update_fields=['unit_cost', 'amount'])
        total += al.amount
    stock_in(balances[(product.pk, wh)], o.qty, (Decimal(total) / o.qty).quantize(Decimal('0.0001')),
             StockLedger.ASM_IN, o.pk, user, amount=total)                    # 나간 금액 그대로 들어온다
    o.status, o.amount, o.updated_by = AssemblyOrder.DONE, total, user
    o.save(update_fields=['status', 'amount', 'updated_by', 'updated_at'])
    on_assembly(o, user)
    audit(user, 'CONFIRM', o, after={'doc_no': o.doc_no, 'amount': total})
    return o


@transaction.atomic
def cancel_assembly(order_id, user):
    """아직 만들지 않은 지시만 취소한다. 완료한 조립의 잘못은 재고 조정으로 바로잡는다."""
    o = AssemblyOrder.objects.select_for_update().get(pk=order_id)
    if o.status != AssemblyOrder.DRAFT:
        raise BusinessError(f'{o.get_status_display()} 상태의 조립 지시는 취소할 수 없습니다.')
    o.status, o.updated_by = AssemblyOrder.CANCELED, user
    o.save(update_fields=['status', 'updated_by', 'updated_at'])
    audit(user, 'CANCEL', o)
    return o
