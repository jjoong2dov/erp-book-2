from decimal import Decimal

from django.test import TestCase

from common.services import BusinessError
from inventory import doc_services as ds
from inventory.models import StockBalance, StockLedger
from sales import services as ss

from .factories import D
from .test_flow import FlowMixin


class ReturnsTest(FlowMixin, TestCase):
    def shipped(self, qty, price=900):
        s = self.sell(qty, price)
        ss.confirm_shipment(s.pk, self.f['u1'])
        return s.lines.get()

    def test_sales_return_restores_cost(self):
        self.buy(10, 500)
        sl = self.shipped(4)
        d = ds.create_sales_return(self.f['seller'], self.f['wh'], D, [(sl, 3)], '불량', self.f['u1'])
        ds.confirm_return(d.pk, self.f['u1'])
        b = self.bal()
        self.assertEqual((b.qty, b.amount), (9, 4500))
        with self.assertRaisesMessage(BusinessError, '반품 가능 수량'):
            d2 = ds.create_sales_return(self.f['seller'], self.f['wh'], D, [(sl, 2)], '불량', self.f['u1'])
            ds.confirm_return(d2.pk, self.f['u1'])
        draft = self.sell(1)                                  # 확정하지 않은 출고는 반품할 수 없다
        with self.assertRaisesMessage(BusinessError, '확정된 출고만'):
            ds.create_sales_return(self.f['seller'], self.f['wh'], D, [(draft.lines.get(), 1)], '불량', self.f['u1'])

    def test_split_sales_return_restores_exact_cost(self):
        self.buy(3, 100)
        self.buy(3, 101)                                      # 6개 603원, 평균 100.5원
        sl = self.shipped(6)                                  # 전부 출고: 원가 603원
        self.assertEqual(sl.amount, 603)
        for _ in range(6):                                    # 1개씩 여섯 번 반품
            d = ds.create_sales_return(self.f['seller'], self.f['wh'], D, [(sl, 1)], '불량', self.f['u1'])
            ds.confirm_return(d.pk, self.f['u1'])
            sl.refresh_from_db()
        b = self.bal()
        self.assertEqual((b.qty, b.amount), (6, 603))         # 나간 원가가 1원도 다르지 않게 돌아온다
        sl2 = self.shipped(6)                                 # 반품 문서 한 장에 같은 출고 줄을 두 번 적어도
        d = ds.create_sales_return(self.f['seller'], self.f['wh'], D, [(sl2, 1), (sl2, 5)], '불량', self.f['u1'])
        ds.confirm_return(d.pk, self.f['u1'])
        self.assertEqual(self.bal().amount, 603)

    def test_purchase_return_at_receipt_cost(self):
        po1 = self.buy(10, 500)
        self.buy(10, 700)   # 20개 12,000 평균 600
        rl = po1.receipts.get().lines.get()
        d = ds.create_purchase_return(self.f['buyer'], self.f['wh'], D, [(rl, 5)], '오배송', self.f['u1'])
        ds.confirm_return(d.pk, self.f['u1'])
        b = self.bal()
        self.assertEqual((b.qty, b.amount, b.avg_cost), (15, 9500, Decimal('633.3333')))

    def test_count_blocks_moves_and_adjusts(self):
        self.buy(10, 500)
        c = ds.open_count(self.f['wh'], D, self.f['u1'])
        s = self.sell(1)
        with self.assertRaisesMessage(BusinessError, '실사 중'):
            ss.confirm_shipment(s.pk, self.f['u1'])
        line = c.lines.get()
        line.counted_qty = 8
        line.save()
        ds.confirm_count(c.pk, self.f['u1'])
        b = self.bal()
        self.assertEqual((b.qty, b.amount), (8, 4000))
        ss.confirm_shipment(s.pk, self.f['u1'])   # 실사가 끝나면 다시 된다
        self.assertEqual(self.bal().qty, 7)

    def test_adjust_needs_cost_when_empty(self):
        with self.assertRaisesMessage(BusinessError, '단가를 직접'):
            ds.adjust(self.f['wh'], D, 'FOUND', [(self.f['note'], 3, None)], self.f['u1'])
        ds.adjust(self.f['wh'], D, 'FOUND', [(self.f['note'], 3, 1000)], self.f['u1'])
        b = StockBalance.objects.get(item=self.f['note'])
        self.assertEqual((b.qty, b.amount), (3, 3000))

    def test_ledger_matches_balance(self):
        self.buy(10, 500)
        self.shipped(3)
        ds.adjust(self.f['wh'], D, 'BROKEN', [(self.f['pen'], -1, None)], self.f['u1'])
        led = StockLedger.objects.filter(item=self.f['pen'])
        b = self.bal()
        self.assertEqual(sum(l.qty for l in led), b.qty)
        self.assertEqual(sum(l.amount for l in led), b.amount)

    def test_split_returns_leave_no_vat(self):
        from finance.models import TradeVoucher
        from finance.services import partner_balance
        self.buy(3, 100)
        sl = self.shipped(3, 505)                      # 세액 151원. 매번 10%를 버리면 50×3 = 150원이라 1원이 남는다
        for _ in range(3):
            ds.confirm_return(ds.create_sales_return(self.f['seller'], self.f['wh'], D, [(sl, 1)], '불량', self.f['u1']).pk,
                              self.f['u1'])
            sl.refresh_from_db()
        self.assertEqual(sum(v.vat for v in TradeVoucher.objects.filter(kind='SALES')), 0)
        self.assertEqual(partner_balance(self.f['seller'])['receivable'], 0)

    def test_free_item_can_be_returned(self):
        po = self.buy(3, 0)                                   # 무상으로 받은 것도 돌려보낼 수 있다
        d = ds.create_purchase_return(self.f['buyer'], self.f['wh'], D, [(po.receipts.get().lines.get(), 3)], '오배송', self.f['u1'])
        ds.confirm_return(d.pk, self.f['u1'])
        self.assertEqual(self.bal().qty, 0)
