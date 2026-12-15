"""결재 종류 등록(앱이 준비될 때 한 번). 새 종류는 여기에 한 덩어리씩 더한다."""
from .registry import Kind, register


def register_all():
    from purchase import services as ps
    from purchase.models import PurchaseOrder
    register(Kind(code='PO', name='발주', field='order',
                  get=lambda pk: PurchaseOrder.objects.get(pk=pk),
                  title=lambda po: f'발주 승인 {po.doc_no} {po.partner_name}',
                  submit=ps.submit_order, approved=ps.approve_order,
                  rejected=ps.reject_order, recalled=ps.recall_order, amount=lambda po: po.total))
