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
                  rejected=rs.reject_request, recalled=rs.recall_request, amount=lambda r: r.est_total))
    register(Kind(code='EX', name='지출 결의', field='expense',
                  get=lambda pk: Expense.objects.get(pk=pk),
                  title=lambda e: f'지출 결의 {e.doc_no} {e.title}',
                  submit=fs.submit_expense, approved=fs.approve_expense,
                  rejected=fs.reject_expense, recalled=fs.recall_expense, amount=lambda e: e.amount))
    from hr import attendance as at
    from hr.models import OvertimeRequest
    register(Kind(code='OT', name='초과 근무', field='overtime',
                  get=lambda pk: OvertimeRequest.objects.get(pk=pk),
                  title=lambda o: f'초과 근무 {o.doc_no} {o.employee.name} {o.work_date}',
                  submit=at.submit_ot, approved=at.approve_ot, rejected=at.reject_ot, recalled=at.recall_ot,
                  amount=lambda o: 0))
    from hr import leave as lv
    from hr.models import LeaveRequest
    register(Kind(code='LV', name='휴가', field='leave',
                  get=lambda pk: LeaveRequest.objects.get(pk=pk),
                  title=lambda r: f'휴가 {r.doc_no} {r.employee.name} {r.start_date}~{r.end_date}',
                  submit=lv.submit_leave, approved=lv.approve_leave, rejected=lv.reject_leave, recalled=lv.recall_leave,
                  amount=lambda r: 0))
