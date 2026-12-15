"""2권 7장: 결재선 규칙과 위임."""
import datetime as dt
import threading

from django.db import IntegrityError, connection, transaction
from django.db.backends.postgresql.psycopg_any import DateRange
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from accounts.models import Department, User
from approval import services as ap
from approval.models import ApprovalRule, Delegation
from common.services import BusinessError
from masters.models import Item, ItemCategory, Partner
from purchase import services as ps

D = dt.date(2027, 3, 2)


def setup_org():
    """관리본부(본부장 oh) ─ 구매팀(팀장 lee, 팀원 kim). 대표 ceo."""
    u = {n: User.objects.create_user(n, password='pw-12345678') for n in ('kim', 'lee', 'oh', 'ceo', 'jung')}
    hq = Department.objects.create(code='M00', name='관리본부', head=u['oh'])
    buy = Department.objects.create(code='M10', name='구매팀', parent=hq, head=u['lee'])
    for n in ('kim', 'lee', 'jung'):
        u[n].department = buy
        u[n].save()
    u['oh'].department = hq
    u['oh'].save()
    ap.add_rule('PO', 0, 500_000, '50만 원 미만 팀장 전결', [('TEAM_HEAD', None)])
    ap.add_rule('PO', 500_000, 5_000_000, '500만 원 미만 본부장 전결', [('TEAM_HEAD', None), ('UPPER_HEAD', None)])
    ap.add_rule('PO', 5_000_000, None, '500만 원 이상 대표 결재',
                [('TEAM_HEAD', None), ('UPPER_HEAD', None), ('USER', u['ceo'])])
    cat = ItemCategory.objects.create(code='C1', name='필기구')
    pen = Item.objects.create(code='P001', name='볼펜 검정', category=cat, unit_code='EA')
    vendor = Partner.objects.create(code='V001', name='가나문구', type='BUY')
    return u, pen, vendor


class ApprovalRuleTest(TestCase):
    def setUp(self):
        self.u, self.pen, self.vendor = setup_org()

    def po(self, qty, by='kim', price=1000):
        return ps.create_order(self.vendor, D, [(self.pen, qty, price)], self.u[by])

    def approvers(self, doc):
        return [l.approver.username for l in doc.lines.order_by('step')]

    def test_line_by_amount(self):
        self.assertEqual(self.approvers(ap.submit_auto('PO', self.po(100).pk, self.u['kim'])), ['lee'])
        self.assertEqual(self.approvers(ap.submit_auto('PO', self.po(1000).pk, self.u['kim'])), ['lee', 'oh'])
        self.assertEqual(self.approvers(ap.submit_auto('PO', self.po(6000).pk, self.u['kim'])), ['lee', 'oh', 'ceo'])

    def test_head_drafting_skips_self(self):
        self.assertEqual(self.approvers(ap.submit_auto('PO', self.po(1000, by='lee').pk, self.u['lee'])), ['oh'])

    def test_stopped_rules_do_not_fall_back(self):
        ApprovalRule.objects.filter(kind='PO').update(is_active=False)
        self.assertTrue(ap.has_rules('PO'))                              # 결재자를 마음대로 고르는 예전 방식으로 돌아가지 않는다
        with self.assertRaisesMessage(BusinessError, '규칙이 0개'):
            ap.submit_auto('PO', self.po(100).pk, self.u['kim'])

    def test_rule_name_stays_in_history(self):
        doc = ap.submit_auto('PO', self.po(100).pk, self.u['kim'], comment='급합니다')
        no = ApprovalRule.objects.get(min_amount=0).pk
        self.assertEqual(doc.history.first().comment, f'[규칙 {no}: 50만 원 미만 팀장 전결] 급합니다')

    def test_overlapping_rule_rejected(self):
        with self.assertRaisesMessage(BusinessError, '겹칩니다'):
            ap.add_rule('PO', 400_000, 600_000, '겹치는 규칙', [('TEAM_HEAD', None)])

    def test_line_is_snapshot(self):
        doc = ap.submit_auto('PO', self.po(1000).pk, self.u['kim'])
        Department.objects.filter(code='M00').update(head=self.u['ceo'])     # 본부장이 바뀌어도
        ApprovalRule.objects.update(is_active=False)                          # 규칙을 꺼도
        self.assertEqual(self.approvers(doc), ['lee', 'oh'])                  # 올린 결재선은 그대로
        ap.approve(doc.pk, self.u['lee'])
        ap.approve(doc.pk, self.u['oh'])
        doc.refresh_from_db()
        self.assertEqual(doc.status, 'APPROVED')

    def test_missing_head(self):
        Department.objects.filter(code='M10').update(head=None)
        with self.assertRaisesMessage(BusinessError, '부서장을 먼저'):
            ap.submit_auto('PO', self.po(100).pk, self.u['kim'])

    def test_delegation(self):
        doc = ap.submit_auto('PO', self.po(100).pk, self.u['kim'])
        with self.assertRaisesMessage(BusinessError, '차례가 아닙니다'):
            ap.approve(doc.pk, self.u['jung'])
        today = timezone.localdate()
        Delegation.objects.create(owner=self.u['lee'], delegate=self.u['jung'],
                                  period=DateRange(today, today + dt.timedelta(days=3)))
        self.assertIn(doc, ap.inbox(self.u['jung']))
        ap.approve(doc.pk, self.u['jung'])
        line = doc.lines.get()
        self.assertEqual((line.approver, line.acted_by, line.comment[:4]), (self.u['lee'], self.u['jung'], '[대결]'))

    def test_delegate_cannot_approve_own_document(self):
        today = timezone.localdate()
        Delegation.objects.create(owner=self.u['lee'], delegate=self.u['kim'],
                                  period=DateRange(today, today + dt.timedelta(days=3)))
        doc = ap.submit_auto('PO', self.po(100).pk, self.u['kim'])
        self.assertNotIn(doc, ap.inbox(self.u['kim']))
        with self.assertRaisesMessage(BusinessError, '자기가 올린 문서'):
            ap.approve(doc.pk, self.u['kim'])
        ap.approve(doc.pk, self.u['lee'])            # 맡긴 본인은 그대로 결재할 수 있다

    def test_delegation_period_overlap_blocked(self):
        today = timezone.localdate()
        Delegation.objects.create(owner=self.u['lee'], delegate=self.u['jung'], period=DateRange(today, today + dt.timedelta(5)))
        with self.assertRaises(IntegrityError), transaction.atomic():
            Delegation.objects.create(owner=self.u['lee'], delegate=self.u['oh'],
                                      period=DateRange(today + dt.timedelta(2), today + dt.timedelta(9)))

    def test_replace_retired_approver(self):
        doc = ap.submit_auto('PO', self.po(1000).pk, self.u['kim'])
        ap.approve(doc.pk, self.u['lee'])
        with self.assertRaisesMessage(BusinessError, '이미 처리한'):
            ap.replace_approver(doc.pk, 1, self.u['jung'], self.u['ceo'])
        ap.replace_approver(doc.pk, 2, self.u['ceo'], self.u['ceo'])
        ap.approve(doc.pk, self.u['ceo'])
        doc.refresh_from_db()
        self.assertEqual(doc.status, 'APPROVED')


class OwnerAndDelegateTogetherTest(TransactionTestCase):
    """본인과 대결자가 동시에 승인을 눌러도 한 번만 처리된다(결재 문서 행 잠금)."""

    def test_once(self):
        u, pen, vendor = setup_org()
        po = ps.create_order(vendor, D, [(pen, 100, 1000)], u['kim'])
        doc = ap.submit_auto('PO', po.pk, u['kim'])
        today = timezone.localdate()
        Delegation.objects.create(owner=u['lee'], delegate=u['jung'], period=DateRange(today, today + dt.timedelta(3)))
        start, ok, errors = threading.Barrier(2), [], []

        def go(who):
            try:
                start.wait(5)
                ap.approve(doc.pk, u[who])
                ok.append(who)
            except BusinessError as e:
                errors.append(str(e))
            finally:
                connection.close()

        ts = [threading.Thread(target=go, args=(w,)) for w in ('lee', 'jung')]
        [t.start() for t in ts]
        [t.join(10) for t in ts]
        self.assertEqual((len(ok), errors), (1, ['이미 끝난 결재입니다.']))
