import datetime as dt

from django.db import IntegrityError, transaction
from django.test import TestCase

from common.services import BusinessError
from finance import services as fs
from finance.models import TradeVoucher
from inventory import doc_services as ds
from sales import services as ss

from .factories import D
from .test_flow import FlowMixin


class FinanceTest(FlowMixin, TestCase):
    def shipped(self, qty, price=900):
        s = self.sell(qty, price)
        ss.confirm_shipment(s.pk, self.f['u1'])
        return s

    def test_vouchers_created_with_vat(self):
        self.buy(10, 500)                    # 매입 5,000 + 500
        s = self.shipped(3, 999)             # 매출 2,997 + 299(버림)
        pv = TradeVoucher.objects.get(kind='PURCHASE')
        sv = TradeVoucher.objects.get(kind='SALES', source_id=s.pk)
        self.assertEqual((pv.supply_amount, pv.vat, pv.total), (5000, 500, 5500))
        self.assertEqual((sv.supply_amount, sv.vat, sv.total), (2997, 299, 3296))

    def test_voucher_not_duplicated(self):
        s = (self.buy(10, 500), self.shipped(2))[1]
        with self.assertRaises(IntegrityError), transaction.atomic():
            fs.make_voucher('SALES', self.f['seller'], D, 'SHIPMENT', s.pk, 1800, self.f['u1'])

    def test_partial_payment_and_balance(self):
        self.buy(10, 500)
        s = self.shipped(10, 1000)            # 매출 10,000 + 1,000
        v = TradeVoucher.objects.get(kind='SALES')
        p = fs.record_payment('IN', self.f['seller'], D, 6000, self.f['u1'])
        fs.allocate(p.pk, v.pk, 6000, self.f['u1'])
        self.assertEqual(fs.partner_balance(self.f['seller'])['receivable'], 5000)
        p2 = fs.record_payment('IN', self.f['seller'], D, 9000, self.f['u1'])
        with self.assertRaisesMessage(BusinessError, '전표의 남은 금액'):
            fs.allocate(p2.pk, v.pk, 9000, self.f['u1'])
        fs.allocate(p2.pk, v.pk, 5000, self.f['u1'])
        v.refresh_from_db()
        self.assertEqual(v.paid, v.total)
        self.assertEqual(fs.partner_balance(self.f['seller'])['receivable'], -4000)  # 선수금처럼 남음

    def test_return_makes_negative_voucher(self):
        self.buy(10, 500)
        s = self.shipped(4, 1000)
        d = ds.create_sales_return(self.f['seller'], self.f['wh'], D, [(s.lines.get(), 1)], '파손', self.f['u1'])
        ds.confirm_return(d.pk, self.f['u1'])
        rv = TradeVoucher.objects.get(source_type='RETURN')
        self.assertEqual((rv.supply_amount, rv.vat, rv.total), (-1000, -100, -1100))
        self.assertEqual(fs.partner_balance(self.f['seller'])['receivable'], 3300)

    def test_open_count_blocks_close(self):
        self.buy(10, 500)
        c = ds.open_count(self.f['wh'], D, self.f['u1'])
        with self.assertRaisesMessage(BusinessError, '진행 중인 재고 실사'):
            fs.close_period('202703', self.f['u1'])
        ds.cancel_count(c.pk, self.f['u1'])
        fs.close_period('202703', self.f['u1'])

    def test_closed_period_blocks(self):
        self.buy(10, 500)
        fs.close_period('202703', self.f['u1'])
        s = self.sell(1)
        with self.assertRaisesMessage(BusinessError, '마감된 기간'):
            ss.confirm_shipment(s.pk, self.f['u1'])
        with self.assertRaisesMessage(BusinessError, '마감된 기간'):
            fs.record_payment('IN', self.f['seller'], dt.date(2027, 2, 28), 100, self.f['u1'])
        with self.assertRaisesMessage(BusinessError, '마감된 기간'):        # 마감된 달의 실사는 시작도 못 한다
            ds.open_count(self.f['wh'], D, self.f['u1'])
        for bad in ('202713', '000001', '２０２７01'):
            with self.assertRaisesMessage(BusinessError, '올바르지'):
                fs.close_period(bad, self.f['u1'])
