"""2권 4장: 부서 트리와 조직 개편."""
import threading

from django.db import IntegrityError, connection, transaction
from django.test import TestCase, TransactionTestCase

from accounts import services as acs
from accounts.models import DataScope, Department, User
from accounts.tree import subtree_ids
from common.services import BusinessError
from common.web import scoped
from purchase import services as ps
from purchase.models import PurchaseOrder
from .factories import D, base


def org():
    """영업본부 ─ 영업1팀, 영업2팀 / 관리본부 ─ 구매팀"""
    hq_s = Department.objects.create(code='S00', name='영업본부')
    s1 = Department.objects.create(code='S10', name='영업1팀', parent=hq_s)
    s2 = Department.objects.create(code='S20', name='영업2팀', parent=hq_s)
    hq_m = Department.objects.create(code='M00', name='관리본부')
    buy = Department.objects.create(code='M10', name='구매팀', parent=hq_m)
    return hq_s, s1, s2, hq_m, buy


class DeptTreeTest(TestCase):
    def setUp(self):
        self.f = base()
        self.hq_s, self.s1, self.s2, self.hq_m, self.buy = org()

    def user(self, name, dept, scope='DEPT'):
        u = User.objects.create_user(name, password='pw-12345678', department=dept)
        DataScope.objects.create(user=u, scope=scope)
        return u

    def test_subtree(self):
        self.assertEqual(sorted(subtree_ids(self.hq_s.pk)), sorted([self.hq_s.pk, self.s1.pk, self.s2.pk]))
        self.assertEqual(subtree_ids(self.s1.pk), [self.s1.pk])
        self.assertEqual(subtree_ids(None), [])

    def test_own_parent_blocked_by_db(self):
        self.s1.parent = self.s1
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.s1.save()

    def test_cycle_blocked(self):
        admin = User.objects.create_superuser('boss', password='pw-12345678')
        with self.assertRaisesMessage(BusinessError, '자기 아래 부서'):
            acs.move_department(self.hq_s, self.s1, admin)
        acs.move_department(self.s2, self.hq_m, admin)      # 사이 부서로 옮기기는 된다
        self.s2.refresh_from_db()
        self.assertEqual(self.s2.parent, self.hq_m)

    def test_scope_dept_and_below(self):
        a = self.user('a1', self.s1)
        b = self.user('b2', self.s2)
        head = self.user('head', self.hq_s)
        po_a = ps.create_order(self.f['buyer'], D, [(self.f['pen'], 1, 100)], a)
        po_b = ps.create_order(self.f['buyer'], D, [(self.f['pen'], 1, 100)], b)
        self.assertEqual((po_a.dept, po_a.dept_name), (self.s1, '영업1팀'))
        mine = lambda u: set(scoped(PurchaseOrder.objects.all(), u).values_list('pk', flat=True))
        self.assertEqual(mine(a), {po_a.pk})                 # 옆 팀 문서는 안 보임
        self.assertEqual(mine(head), {po_a.pk, po_b.pk})     # 본부장은 아래 팀 문서가 보임

    def test_transfer_keeps_old_docs_dept(self):
        admin = User.objects.create_superuser('boss', password='pw-12345678')
        a = self.user('a1', self.s1)
        po = ps.create_order(self.f['buyer'], D, [(self.f['pen'], 1, 100)], a)
        acs.transfer(a, self.buy, admin)
        po.refresh_from_db()
        self.assertEqual((po.dept, po.dept_name), (self.s1, '영업1팀'))   # 문서는 만든 당시 부서
        a.refresh_from_db()
        self.assertNotIn(po.pk, scoped(PurchaseOrder.objects.all(), a).filter(dept=self.s1).exclude(
            created_by=a).values_list('pk', flat=True))
        # 내 것(OWN) 범위였다면 작성자라서 계속 보인다. DEPT 범위에서는 새 부서 기준이므로 안 보인다.
        self.assertFalse(scoped(PurchaseOrder.objects.filter(pk=po.pk), a).exists())
        c = self.user('c1', self.s1)                          # 그 팀에 남은 사람에게는 보인다
        self.assertTrue(scoped(PurchaseOrder.objects.filter(pk=po.pk), c).exists())

    def test_moving_team_moves_visibility(self):
        admin = User.objects.create_superuser('boss', password='pw-12345678')
        a = self.user('a1', self.s2)
        po = ps.create_order(self.f['buyer'], D, [(self.f['pen'], 1, 100)], a)
        head_s, head_m = self.user('hs', self.hq_s), self.user('hm', self.hq_m)
        acs.move_department(self.s2, self.hq_m, admin)       # 영업2팀을 관리본부 밑으로
        self.assertFalse(scoped(PurchaseOrder.objects.filter(pk=po.pk), head_s).exists())
        self.assertTrue(scoped(PurchaseOrder.objects.filter(pk=po.pk), head_m).exists())


class ConcurrentDeptMoveTest(TransactionTestCase):
    """A 를 B 밑으로, B 를 A 밑으로 동시에 옮기면 하나만 성공해야 한다(순환 방지)."""

    def test_no_cycle(self):
        a = Department.objects.create(code='A', name='가팀')
        b = Department.objects.create(code='B', name='나팀')
        admin = User.objects.create_superuser('boss', password='pw-12345678')
        start, ok, errors = threading.Barrier(2), [], []

        def move(x, y):
            try:
                start.wait(5)
                acs.move_department(x, y, admin)
                ok.append(x.code)
            except BusinessError as e:
                errors.append(str(e))
            finally:
                connection.close()

        ts = [threading.Thread(target=move, args=(a, b)), threading.Thread(target=move, args=(b, a))]
        [t.start() for t in ts]
        [t.join(10) for t in ts]
        self.assertEqual((len(ok), len(errors)), (1, 1))
        a.refresh_from_db()
        b.refresh_from_db()
        self.assertFalse(a.parent_id == b.pk and b.parent_id == a.pk)
