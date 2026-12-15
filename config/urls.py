from django.contrib import admin
from django.contrib.auth import views as auth
from django.urls import path

from accounting import views as bv
from accounts import views as dep
from approval import rule_views as rv
from approval import views as av
from common import audit_views as adv
from common import upload_views as uv
from common import views as cv
from finance import expense_views as ev
from finance import views as fv
from hr import time_views as tv
from hr import views as hv
from inventory import doc_views as dv
from inventory import move_views as mvv
from inventory import views as iv
from masters import views as mv
from payroll import run_views as rnv
from payroll import views as yv
from purchase import request_views as rqv
from purchase import views as pv
from sales import views as sv

urlpatterns = [
    path('', cv.home, name='home'),
    path('login/', auth.LoginView.as_view(), name='login'),
    path('logout/', auth.LogoutView.as_view(), name='logout'),
    path('admin/', admin.site.urls),

    path('partners/', mv.partner_list, name='partner_list'),
    path('partners/new/', mv.partner_edit, name='partner_new'),
    path('partners/<int:pk>/', mv.partner_edit, name='partner_edit'),
    path('items/', mv.item_list, name='item_list'),
    path('items/new/', mv.item_edit, name='item_new'),
    path('items/<int:pk>/', mv.item_edit, name='item_edit'),

    path('prices/', mv.price_list, name='price_list'),
    path('prices/new/', mv.price_new, name='price_new'),
    path('prices/<int:pk>/end/', mv.price_end, name='price_end'),

    path('po/', pv.po_list, name='po_list'),
    path('po/new/', pv.po_new, name='po_new'),
    path('po/<int:pk>/', pv.po_detail, name='po_detail'),
    path('po/<int:pk>/submit/', pv.po_submit, name='po_submit'),
    path('po/<int:pk>/cancel/', pv.po_cancel, name='po_cancel'),
    path('po/<int:pk>/receipt/', pv.receipt_new, name='receipt_new'),
    path('receipt/<int:pk>/confirm/', pv.receipt_confirm, name='receipt_confirm'),

    path('so/', sv.so_list, name='so_list'),
    path('so/new/', sv.so_new, name='so_new'),
    path('so/<int:pk>/', sv.so_detail, name='so_detail'),
    path('so/<int:pk>/confirm/', sv.so_confirm, name='so_confirm'),
    path('so/<int:pk>/shipment/', sv.shipment_new, name='shipment_new'),
    path('shipment/<int:pk>/confirm/', sv.shipment_confirm, name='shipment_confirm'),

    path('stock/', iv.stock_list, name='stock_list'),
    path('stock/<int:item_id>/ledger/', iv.ledger, name='ledger'),

    path('stock/movement/', iv.movement, name='movement'),
    path('returns/', dv.return_list, name='return_list'),
    path('shipment/<int:pk>/return/', dv.return_from_shipment, name='return_from_shipment'),
    path('receipt/<int:pk>/return/', dv.return_from_receipt, name='return_from_receipt'),
    path('adjust/new/', dv.adjust_new, name='adjust_new'),
    path('counts/', dv.count_list, name='count_list'),
    path('counts/open/', dv.count_open, name='count_open'),
    path('counts/<int:pk>/', dv.count_detail, name='count_detail'),

    path('approval/', av.inbox, name='approval_inbox'),
    path('approval/<int:pk>/', av.detail, name='approval_detail'),
    path('approval/<int:pk>/attach/', av.attach_upload, name='attach_upload'),
    path('attach/<int:pk>/', av.attach_download, name='attach_download'),
    path('approval/<int:pk>/<str:action>/', av.act, name='approval_act'),

    path('audit/', adv.audit_list, name='audit_list'),
    path('vouchers/', fv.voucher_list, name='voucher_list'),
    path('balances/', fv.balance_list, name='balance_list'),
    path('close/', fv.close_list, name='close_list'),
    path('opening/', uv.opening_upload, name='opening_upload'),
    path('opening/template/', uv.opening_template, name='opening_template'),
    path('opening/<int:pk>/', uv.opening_preview, name='opening_preview'),
    path('opening/<int:pk>/confirm/', uv.opening_confirm, name='opening_confirm'),
    path('payslips/', yv.payslip_list, name='payslip_list'),
    path('payslips/<int:pk>/', yv.payslip, name='payslip'),
    path('payments/', fv.payment_list, name='payment_list'),
    path('payments/new/', fv.payment_new, name='payment_new'),
    path('payments/<int:pk>/', fv.payment_detail, name='payment_detail'),

    # ---- 2권 ----
    path('depts/', dep.dept_tree, name='dept_tree'),                                       # 4장
    path('depts/new/', dep.dept_edit, name='dept_new'),
    path('depts/<int:pk>/', dep.dept_edit, name='dept_edit'),
    path('employees/', hv.employee_list, name='employee_list'),                            # 5장
    path('employees/new/', hv.employee_new, name='employee_new'),
    path('employees/<int:pk>/', hv.employee_detail, name='employee_detail'),
    path('employees/<int:pk>/move/', hv.employee_move, name='employee_move'),
    path('employees/<int:pk>/retire/', hv.employee_retire, name='employee_retire'),
    path('holidays/', hv.holiday_list, name='holiday_list'),
    path('holidays/new/', hv.holiday_new, name='holiday_new'),
    path('rules/', rv.rule_list, name='rule_list'),                                        # 7장
    path('rules/new/', rv.rule_new, name='rule_new'),
    path('rules/<int:pk>/', rv.rule_detail, name='rule_detail'),
    path('rules/<int:pk>/stop/', rv.rule_stop, name='rule_stop'),
    path('rules/approver/', rv.approver_change, name='approver_change'),
    path('delegations/', rv.delegation_list, name='delegation_list'),
    path('delegations/new/', rv.delegation_new, name='delegation_new'),
    path('requests/', rqv.request_list, name='request_list'),                              # 8장
    path('requests/new/', rqv.request_new, name='request_new'),
    path('requests/<int:pk>/', rqv.request_detail, name='request_detail'),
    path('requests/<int:pk>/submit/', rqv.request_submit, name='request_submit'),
    path('requests/<int:pk>/convert/', rqv.request_convert, name='request_convert'),
    path('expenses/', ev.expense_list, name='expense_list'),
    path('expenses/new/', ev.expense_new, name='expense_new'),
    path('expenses/<int:pk>/', ev.expense_detail, name='expense_detail'),
    path('expenses/<int:pk>/submit/', ev.expense_submit, name='expense_submit'),
    path('expenses/<int:pk>/pay/', ev.expense_pay, name='expense_pay'),
    path('transfers/', mvv.transfer_list, name='transfer_list'),                           # 9장
    path('transfers/new/', mvv.transfer_new, name='transfer_new'),
    path('allocations/<int:pk>/undo/', ev.alloc_undo, name='alloc_undo'),                  # 10장
    path('payments/<int:pk>/refund/', ev.payment_refund, name='payment_refund'),
    path('books/open/', bv.books_open, name='books_open'),                                 # 11~13장
    path('books/journal/', bv.journal_list, name='journal_list'),
    path('books/journal/new/', bv.journal_new, name='journal_new'),
    path('books/journal/<int:pk>/', bv.journal_detail, name='journal_detail'),
    path('books/journal/<int:pk>/post/', bv.journal_post, name='journal_post'),
    path('books/journal/<int:pk>/reverse/', bv.journal_reverse, name='journal_reverse'),
    path('books/trial/', bv.trial_balance, name='trial_balance'),
    path('books/income/', bv.income, name='income'),
    path('books/position/', bv.position, name='position'),
    path('books/reconcile/', bv.reconcile, name='reconcile'),
    path('attendance/', tv.attendance_month, name='attendance_month'),                     # 14장
    path('attendance/compute/', tv.attendance_compute, name='attendance_compute'),
    path('attendance/punch/', tv.punch_new, name='punch_new'),
    path('attendance/<int:pk>/', tv.attendance_person, name='attendance_person'),
    path('overtime/', tv.overtime_list, name='overtime_list'),
    path('overtime/new/', tv.overtime_new, name='overtime_new'),
    path('overtime/<int:pk>/', tv.overtime_detail, name='overtime_detail'),
    path('overtime/<int:pk>/submit/', tv.overtime_submit, name='overtime_submit'),
    path('leaves/', tv.leave_list, name='leave_list'),                                     # 15장
    path('leaves/new/', tv.leave_new, name='leave_new'),
    path('leaves/balance/', tv.leave_balance, name='leave_balance'),
    path('leaves/grant/', tv.leave_grant, name='leave_grant'),
    path('leaves/judge/', tv.leave_judge, name='leave_judge'),
    path('leaves/<int:pk>/', tv.leave_detail, name='leave_detail'),
    path('leaves/<int:pk>/submit/', tv.leave_submit, name='leave_submit'),
    path('leaves/<int:pk>/cancel/', tv.leave_cancel, name='leave_cancel'),
    path('payroll/', rnv.payroll_list, name='payroll_list'),                               # 16~17장
    path('payroll/new/', rnv.payroll_new, name='payroll_new'),
    path('payroll/pays/', rnv.pay_list, name='pay_list'),
    path('payroll/pays/new/', rnv.pay_set, name='pay_set'),
    path('payroll/profile/new/', rnv.profile_set, name='profile_set'),
    path('payroll/adjust/', rnv.adjust_list, name='adjust_list'),
    path('payroll/adjust/new/', rnv.pay_adjust, name='pay_adjust'),
    path('payroll/rules/', rnv.payrule_list, name='payrule_list'),
    path('payroll/rules/new/', rnv.payrule_new, name='payrule_new'),
    path('payroll/<int:pk>/', rnv.payroll_detail, name='payroll_detail'),
    path('payroll/<int:pk>/person/<int:emp>/', rnv.payroll_person, name='payroll_person'),
    path('payroll/<int:pk>/<str:action>/', rnv.payroll_act, name='payroll_act'),
    path('boms/', mvv.bom_list, name='bom_list'),                                          # 18장
    path('boms/new/', mvv.bom_new, name='bom_new'),
    path('assemblies/', mvv.assembly_list, name='assembly_list'),
    path('assemblies/new/', mvv.assembly_new, name='assembly_new'),
    path('assemblies/<int:pk>/', mvv.assembly_detail, name='assembly_detail'),
    path('assemblies/<int:pk>/<str:action>/', mvv.assembly_act, name='assembly_act'),
]
