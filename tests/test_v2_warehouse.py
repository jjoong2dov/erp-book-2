"""2권 9장: 여러 창고와 창고 이동."""
import threading
from decimal import Decimal

from django.db import IntegrityError, connection, transaction
from django.test import TestCase, TransactionTestCase

from accounts.models import DataScope
from common.services import BusinessError
from common.web import wh_scoped
from inventory import doc_services as ds
from inventory.models import StockBalance, StockOpening, StockTransfer
from inventory.services import post_openings, reconcile
from masters.models import Warehouse, WarehouseAccess
from .factories import D, base


def two_wh():
    f = base()
    f['wh2'] = Warehouse.objects.create(code='W2', name='물류센터')
    StockOpening.objects.create(item=f['pen'], warehouse=f['wh'], qty=3, unit_cost=Decimal('333.3333'),
                                created_by=f['u1'], updated_by=f['u1'])
    StockOpening.objects.create(item=f['pen'], warehouse=f['wh2'], qty=10, unit_cost=500,
                                created_by=f['u1'], updated_by=f['u1'])
    with transaction.atomic():
        post_openings(f['u1'])
    return f


def bal(item, wh):
    b = StockBalance.objects.get(item=item, warehouse=wh)
    return b.qty, b.amount


class TransferTest(TestCase):
    def setUp(self):
        self.f = two_wh()

    def test_amount_moves_exactly(self):
        f = self.f
        self.assertEqual(bal(f['pen'], f['wh']), (3, 1000))
        ds.transfer(f['wh'], f['wh2'], D, [(f['pen'], 1)], f['u1'])     # 333.3333 × 1 → 333원
        ds.transfer(f['wh'], f['wh2'], D, [(f['pen'], 2)], f['u1'])     # 마지막 2개 → 남은 667원 통째로
        self.assertEqual(bal(f['pen'], f['wh']), (0, 0))
        self.assertEqual(bal(f['pen'], f['wh2']), (13, 6000))           # 5,000 + 1,000: 회사 전체 재고 금액 그대로
        self.assertEqual(reconcile(), [])

    def test_not_enough_stock_rolls_back(self):
        f = self.f
        with self.assertRaisesMessage(BusinessError, '재고가 부족'):
            ds.transfer(f['wh'], f['wh2'], D, [(f['pen'], 4)], f['u1'])
        self.assertEqual(StockTransfer.objects.count(), 0)              # 문서도 남지 않는다
        self.assertEqual(bal(f['pen'], f['wh2']), (10, 5000))

    def test_same_wh_blocked(self):
        with self.assertRaisesMessage(BusinessError, '같은 창고'):
            ds.transfer(self.f['wh'], self.f['wh'], D, [(self.f['pen'], 1)], self.f['u1'])
        with self.assertRaises(IntegrityError), transaction.atomic():
            StockTransfer.objects.create(doc_no='X', from_wh=self.f['wh'], to_wh=self.f['wh'], transfer_date=D)

    def test_counting_wh_blocked(self):
        f = self.f
        ds.open_count(f['wh2'], D, f['u1'])
        with self.assertRaisesMessage(BusinessError, '실사 중'):
            ds.transfer(f['wh'], f['wh2'], D, [(f['pen'], 1)], f['u1'])

    def test_my_warehouses(self):
        f = self.f
        DataScope.objects.create(user=f['u1'], scope='DEPT')
        qs = StockBalance.objects.all()
        self.assertEqual(wh_scoped(qs, f['u1']).count(), 2)               # 권한 줄 없음 → 전부
        WarehouseAccess.objects.create(user=f['u1'], warehouse=f['wh2'])
        self.assertEqual(list(wh_scoped(qs, f['u1']).values_list('warehouse__code', flat=True)), ['W2'])


class CrossTransferTest(TransactionTestCase):
    """W1→W2, W2→W1 이동이 동시에 와도 교착 없이 둘 다 끝난다(잠금 순서가 같으므로)."""

    def test_no_deadlock(self):
        f = two_wh()
        for w in (f['wh'], f['wh2']):
            StockOpening.objects.create(item=f['note'], warehouse=w, qty=10, unit_cost=1200,
                                        created_by=f['u1'], updated_by=f['u1'])
        with transaction.atomic():
            post_openings(f['u1'])
        start, errors = threading.Barrier(2), []

        def go(a, b, item):
            try:
                start.wait(5)
                ds.transfer(a, b, D, [(f['pen'], 1), (f['note'], 1)] if item else [(f['note'], 1), (f['pen'], 1)],
                            f['u1'])
            except Exception as e:
                errors.append(repr(e))
            finally:
                connection.close()

        ts = [threading.Thread(target=go, args=(f['wh'], f['wh2'], True)),
              threading.Thread(target=go, args=(f['wh2'], f['wh'], False))]
        [t.start() for t in ts]
        [t.join(15) for t in ts]
        self.assertEqual(errors, [])          # 교착(deadlock)으로 하나가 죽지 않았다
        self.assertEqual(reconcile(), [])
