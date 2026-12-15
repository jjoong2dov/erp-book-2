from django.core.management import call_command
from django.db import DatabaseError, connection, transaction
from django.test import TestCase

from common.services import audit
from common.management.commands.check_audit import missing
from common.models import AuditLog
from purchase.models import Receipt

from .test_flow import FlowMixin


class AuditTest(FlowMixin, TestCase):
    def test_append_only(self):
        self.buy(10, 500)
        a = AuditLog.objects.first()
        with self.assertRaisesMessage(DatabaseError, '감사 기록은 고치거나 지울 수 없습니다'), transaction.atomic():
            AuditLog.objects.filter(pk=a.pk).update(action='HACK')
        with self.assertRaisesMessage(DatabaseError, '감사 기록은 고치거나 지울 수 없습니다'), transaction.atomic():
            AuditLog.objects.filter(pk=a.pk).delete()
        a.refresh_from_db()
        self.assertNotEqual(a.action, 'HACK')

    def test_check_audit_finds_gap(self):
        self.buy(10, 500)
        self.assertEqual(missing(), [])
        call_command('check_audit', stdout=open('/dev/null', 'w'))
        # 서비스 함수를 거치지 않고 확정한 척하면 점검에 걸린다
        rc = Receipt.objects.get()
        rc2 = Receipt.objects.create(doc_no='GR-TEST', order=rc.order, warehouse=rc.warehouse,
                                     received_date=rc.received_date, status='CONFIRMED',
                                     created_by=rc.created_by, updated_by=rc.updated_by)
        self.assertEqual(missing(), [('purchase_receipt', rc2.pk, 'GR-TEST')])
        audit(rc.created_by, 'CREATE', rc2)                      # 만든 기록만으로는 부족하다. 확정한 기록이 있어야 한다
        self.assertEqual(len(missing()), 1)
