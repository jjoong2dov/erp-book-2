"""2권 6장: 결재 문서 일반화."""
from django.db import IntegrityError, transaction
from django.test import TestCase

from accounts.models import User
from approval import services as ap
from approval.models import ApprovalDoc
from approval.registry import KINDS, Kind, kind_of
from common.services import BusinessError
from purchase import services as ps
from .factories import D, base


class ApprovalKindTest(TestCase):
    def setUp(self):
        self.f = base()
        self.boss = User.objects.create_user('boss', password='pw-12345678')
        self.po = ps.create_order(self.f['buyer'], D, [(self.f['pen'], 10, 500)], self.f['u1'])

    def test_po_goes_through_kind_table(self):
        doc = ap.submit_doc('PO', self.po.pk, [self.f['u2']], self.f['u1'])
        self.assertEqual((doc.kind, doc.order_id, ap.target_id(doc)), ('PO', self.po.pk, self.po.pk))
        ap.approve(doc.pk, self.f['u2'])
        self.po.refresh_from_db()
        self.assertEqual(self.po.status, 'APPROVED')
        with self.assertRaisesMessage(BusinessError, '이미 끝난 결재'):   # 두 번째 승인은 처리 함수까지 못 간다
            ap.approve(doc.pk, self.f['u2'])

    def test_handler_failure_rolls_back_approval(self):
        """처리 함수가 실패하면 결재 승인도 남지 않는다(같은 트랜잭션)."""
        doc = ap.submit(self.po.pk, [self.f['u2']], self.f['u1'])
        po_kind = KINDS['PO']

        def fail(pk, user):
            raise BusinessError('발주 확정 실패(시험용)')
        KINDS['PO'] = Kind(**{**po_kind.__dict__, 'approved': fail})
        try:
            with self.assertRaisesMessage(BusinessError, '시험용'):
                ap.approve(doc.pk, self.f['u2'])
        finally:
            KINDS['PO'] = po_kind
        doc.refresh_from_db()
        self.assertEqual((doc.status, doc.lines.get().status), ('IN_PROGRESS', 'WAITING'))

    def test_target_must_match_kind(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            ApprovalDoc.objects.create(kind='PO', order=None, title='빈 대상', drafter=self.f['u1'])

    def test_unknown_kind(self):
        with self.assertRaises(LookupError):
            kind_of('NOPE')
