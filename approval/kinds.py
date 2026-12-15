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
    from finance import services as fs
    from finance.models import Expense
    from purchase import request_services as rs
    from purchase.models import PurchaseRequest
    register(Kind(code='PR', name='구매 요청', field='request',
                  get=lambda pk: PurchaseRequest.objects.get(pk=pk),
                  title=lambda r: f'구매 요청 {r.doc_no} ({r.dept_name})',
                  submit=rs.submit_request, approved=rs.approve_request,
                  rejected=rs.reject_request, recalled=rs.recall_request, amount=lambda r: r.est_total,
                  facts=lambda r: [('어림 금액', f'{r.est_total:,}원'), ('필요한 날', r.need_by or ''), ('메모', r.memo),
                                   *((l.item_name, f'{l.qty:,}개 × {l.est_price:,}원') for l in r.lines.order_by('line_no'))]))
    register(Kind(code='EX', name='지출 결의', field='expense',
                  get=lambda pk: Expense.objects.get(pk=pk),
                  title=lambda e: f'지출 결의 {e.doc_no} {e.title}',
                  submit=fs.submit_expense, approved=fs.approve_expense,
                  rejected=fs.reject_expense, recalled=fs.recall_expense, amount=lambda e: e.amount,
                  facts=lambda e: [('받는 곳', e.payee.name), ('금액', f'{e.amount:,}원'), ('일자', e.expense_date)]))
