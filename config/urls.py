from django.contrib import admin
from django.contrib.auth import views as auth
from django.urls import path

from approval import views as av
from common import audit_views as adv
from common import upload_views as uv
from common import views as cv
from finance import views as fv
from inventory import doc_views as dv
from inventory import views as iv
from masters import views as mv
from payroll import views as yv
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
    path('payments/new/', fv.payment_new, name='payment_new'),
    path('payments/<int:pk>/', fv.payment_detail, name='payment_detail'),
]
