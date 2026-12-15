"""2권 18장: BOM 과 조립."""
import datetime as dt
import threading
from decimal import Decimal

from django.db import IntegrityError, connection, transaction
from django.test import TestCase, TransactionTestCase

from accounting import reports as rp
from accounting import services as acc
from accounts.models import User
from common.services import BusinessError
from inventory import assembly as asm
from inventory import doc_services as ds
from inventory.models import AssemblyOrder, StockBalance, StockLedger, StockOpening
from inventory.services import post_openings, reconcile
from masters.models import Item
from sales import services as ss

from .factories import base

D = dt.date(2027, 4, 5)


def setup_items(f):
    """필기 세트 = 볼펜 2 + 노트 1 + 상자 1. 볼펜·노트는 상품, 상자는 원재료."""
    f['box'] = Item.objects.create(code='M001', name='포장 상자', category=f['pen'].category, unit_code='EA',
                                   stock_type='MATERIAL')
    f['set'] = Item.objects.create(code='S001', name='필기 세트', category=f['pen'].category, unit_code='EA',
                                   stock_type='PRODUCT')
    for it, qty, cost in ((f['pen'], 100, '333.3333'), (f['note'], 40, '1200'), (f['box'], 30, '150')):
        StockOpening.objects.create(item=it, warehouse=f['wh'], qty=qty, unit_cost=Decimal(cost),
                                    created_by=f['u1'], updated_by=f['u1'])
    with transaction.atomic():
        post_openings(f['u1'])
    f['bom'] = asm.save_bom(f['set'], [(f['pen'], 2), (f['note'], 1), (f['box'], 1)], f['u1'])
    return f


class AssemblyTest(TestCase):
    def setUp(self):
        self.f = setup_items(base())
        self.u = self.f['u1']

    def bal(self, key):
        return StockBalance.objects.filter(item=self.f[key]).first()

    def make(self, qty):
        return asm.create_assembly(self.f['set'], qty, self.f['wh'], D, self.u)

    def test_complete_moves_stock_and_cost(self):
        total = sum(b.amount for b in StockBalance.objects.all())
        o = asm.complete_assembly(self.make(10).pk, self.u)
        self.assertEqual((self.bal('pen').qty, self.bal('note').qty, self.bal('box').qty, self.bal('set').qty),
                         (80, 30, 20, 10))
        self.assertEqual(o.amount, 6_667 + 12_000 + 1_500)               # 333.33 × 20 은 원 단위 반올림
        self.assertEqual(self.bal('set').amount, o.amount)
        self.assertEqual(sum(b.amount for b in StockBalance.objects.all()), total)   # 재고 총액은 그대로
        self.assertEqual(reconcile(), [])
        with self.assertRaisesMessage(BusinessError, '완료 상태'):
            asm.complete_assembly(o.pk, self.u)

    def test_shortage_lists_all_and_changes_nothing(self):
        o = self.make(45)
        self.assertEqual([(i.code, need, short) for i, need, _, short in
                          asm.requirement(o.bom, 45, self.f['wh'])],
                         [('M001', 45, 15), ('N001', 45, 5), ('P001', 90, 0)])
        with self.assertRaisesMessage(BusinessError, '노트 A5 5개, 포장 상자 15개'):
            asm.complete_assembly(o.pk, self.u)
        self.assertFalse(StockLedger.objects.filter(source_type__in=['ASOUT', 'ASIN']).exists())

    def test_bom_rules_and_versions(self):
        f = self.f
        with self.assertRaisesMessage(BusinessError, '제품이 아닙니다'):
            asm.save_bom(f['pen'], [(f['box'], 1)], self.u)
        with self.assertRaisesMessage(BusinessError, '한 단계 BOM'):
            asm.save_bom(f['set'], [(f['set'], 1)], self.u)
        o = self.make(1)
        b2 = asm.save_bom(f['set'], [(f['pen'], 5)], self.u)
        self.assertEqual(b2.version, 2)
        asm.complete_assembly(o.pk, self.u)                              # 먼저 낸 지시는 1번 버전 구성 그대로
        self.assertEqual(self.bal('pen').qty, 98)

    def test_books_by_stock_type(self):
        f = self.f
        acc.open_books(dt.date(2027, 4, 1), 0, self.u)
        self.assertEqual((acc.balance('146'), acc.balance('153'), acc.balance('150')), (81_333, 4_500, 0))
        asm.complete_assembly(self.make(10).pk, self.u)
        self.assertEqual((acc.balance('146'), acc.balance('153'), acc.balance('150')), (62_666, 3_000, 20_167))
        so = ss.create_order(f['seller'], D, [(f['set'], 4, 5000), (f['pen'], 10, 900)], self.u)
        ss.confirm_order(so.pk, self.u)
        s = ss.create_shipment(so.pk, f['wh'], D, [(l, l.qty) for l in so.lines.all()], self.u)
        ss.confirm_shipment(s.pk, self.u)
        self.assertEqual((-acc.balance('404'), -acc.balance('401')), (20_000, 9_000))     # 제품 매출·상품 매출
        self.assertEqual(acc.balance('455'), 8_067)                                      # 20,167 × 4/10
        ret = ds.create_sales_return(f['seller'], f['wh'], D, [(s.lines.get(item=f['set']), 1)], '불량', self.u)
        ds.confirm_return(ret.pk, self.u)
        self.assertEqual(-acc.balance('404'), 15_000)
        ds.adjust(f['wh'], D, 'BROKEN', [(f['box'], -2, None), (f['set'], -1, None)], self.u)
        self.assertEqual(rp.reconcile_books(), [])

    def test_stock_type_fixed_after_trade(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Item.objects.filter(pk=self.f['pen'].pk).update(stock_type='MATERIAL')
        with self.assertRaises(IntegrityError), transaction.atomic():                     # 거래 전이라도 자재 명세서가 있으면 안 된다
            Item.objects.filter(pk=self.f['set'].pk).update(stock_type='GOODS')
        new = Item.objects.create(code='M009', name='리본', category=self.f['pen'].category, unit_code='EA')
        Item.objects.filter(pk=new.pk).update(stock_type='MATERIAL')                      # 아직 쓰이지 않은 품목은 된다

    def test_item_form_explains(self):
        self.client.force_login(User.objects.create_superuser('root', password='pw-12345678'))
        p = self.f['pen']
        r = self.client.post(f'/items/{p.pk}/', dict(code=p.code, name=p.name, category=p.category_id, unit_code='EA',
                                                     stock_type='MATERIAL', is_active='on'))
        self.assertContains(r, '재고 종류는 바꿀 수 없습니다')

    def test_cancel(self):
        o = self.make(1)
        asm.cancel_assembly(o.pk, self.u)
        with self.assertRaisesMessage(BusinessError, '취소 상태'):
            asm.complete_assembly(o.pk, self.u)


class AssemblyRaceTest(TransactionTestCase):
    def test_two_orders_share_last_materials(self):
        """상자 30개로 20개짜리 지시 둘을 동시에 완료하면 하나만 된다."""
        f = setup_items(base())
        ids = [asm.create_assembly(f['set'], 20, f['wh'], D, f['u1']).pk for _ in range(2)]
        gate, out = threading.Barrier(2), []

        def work(pk):
            try:
                gate.wait(10)
                asm.complete_assembly(pk, f['u1'])
                out.append('ok')
            except BusinessError as e:
                out.append(str(e)[:7])
            finally:
                connection.close()
        ts = [threading.Thread(target=work, args=(i,)) for i in ids]
        [t.start() for t in ts]
        [t.join(30) for t in ts]
        self.assertEqual(sorted(out), ['ok', '자재가 모자랍니다'[:7]])
        self.assertEqual(AssemblyOrder.objects.filter(status='DONE').count(), 1)
        self.assertEqual(StockBalance.objects.get(item=f['box']).qty, 10)
        self.assertEqual(reconcile(), [])
