"""2권 13장: 대사·시산표·재무제표·마감."""
import datetime as dt
from decimal import Decimal

from django.db import transaction
from django.test import TestCase

from accounting import reports as rp
from accounting import services as acc
from accounts.models import User
from common.services import BusinessError
from finance import services as fs
from inventory.models import StockBalance, StockOpening
from inventory.services import post_openings
from purchase import services as ps
from approval import services as ap
from sales import services as ss
from .factories import base

START = dt.date(2027, 4, 1)


def day(d):
    return dt.date(2027, 4, d)


class ClosingTest(TestCase):
    def setUp(self):
        self.f = f = base()
        self.boss = User.objects.create_superuser('cfo', password='pw-12345678')
        StockOpening.objects.create(item=f['pen'], warehouse=f['wh'], qty=20, unit_cost=Decimal('450'),
                                    created_by=f['u1'], updated_by=f['u1'])
        with transaction.atomic():
            post_openings(f['u1'])
        acc.open_books(START, 1_000_000, f['u1'], capital=500_000)
        kim, lee = f['u1'], f['u2']
        po = ps.create_order(f['buyer'], day(2), [(f['pen'], 100, 500)], kim)
        ap.approve(ap.submit(po.pk, [lee], kim).pk, lee)
        r = ps.create_receipt(po.pk, f['wh'], day(3), [(po.lines.get(), 100)], kim)
        ps.confirm_receipt(r.pk, kim)
        so = ss.create_order(f['seller'], day(5), [(f['pen'], 30, 900)], kim)
        ss.confirm_order(so.pk, kim)
        s = ss.create_shipment(so.pk, f['wh'], day(6), [(so.lines.get(), 30)], kim)
        ss.confirm_shipment(s.pk, kim)
        fs.record_payment('IN', f['seller'], day(20), 50000, kim)      # 29,700 매출보다 더 받음 → 선수금

    def test_reconcile_clean(self):
        self.assertEqual(rp.reconcile_books(), [])

    def test_reconcile_finds_difference(self):
        StockBalance.objects.filter(item=self.f['pen']).update(amount=1)     # 업무 데이터가 틀어지면
        diff = rp.reconcile_books()
        self.assertEqual(diff[0][0], '146')

    def test_trial_balance_and_statements(self):
        tb = rp.trial_balance(START, day(30))
        self.assertEqual(sum(r['debit'] for r in tb), sum(r['credit'] for r in tb))
        self.assertEqual(sum(r['closing'] for r in tb), 0)
        pl = rp.income_statement(START, day(30))
        self.assertEqual(pl['revenue'], 27000)
        # 120개 이동평균 (9,000 + 50,000) / 120 = 491.67 → 30개 원가 14,750
        self.assertEqual(acc.balance('451'), 14750)
        self.assertEqual(pl['net'], 27000 - 14750)
        bs = rp.balance_sheet(day(30))
        self.assertEqual(bs['total_assets'], bs['total_liab_equity'])
        liab = dict((x[0], x[2]) for x in bs['liabilities'])
        self.assertEqual(liab['259*'], 50000 - 29700)                      # 더 받은 돈은 선수금으로 보인다

    def test_close_order_and_reopen(self):
        u = self.boss
        with self.assertRaisesMessage(BusinessError, '업무 마감을 먼저'):
            fs.close_period('202704', u, kind='BOOKS')
        fs.close_period('202704', u)
        with self.assertRaisesMessage(BusinessError, '근태 마감을 먼저'):
            fs.close_period('202704', u, kind='PAYROLL')
        fs.close_period('202704', u, kind='ATTEND')
        fs.close_period('202704', u, kind='PAYROLL')
        fs.close_period('202704', u, kind='BOOKS')
        with self.assertRaisesMessage(BusinessError, '다음 단계 마감'):
            fs.reopen_period('202704', u, 'TRADE', '입고 누락')
        with self.assertRaisesMessage(BusinessError, '권한이 없습니다'):
            fs.reopen_period('202704', self.f['u1'], 'BOOKS', '입고 누락')
        fs.reopen_period('202704', u, 'BOOKS', '입고 누락')
        fs.reopen_period('202704', u, 'TRADE', '입고 누락')
        fs.record_payment('IN', self.f['seller'], day(28), 1000, self.f['u1'])     # 다시 열린 달에 거래

    def test_books_close_blocked_when_not_reconciled(self):
        u = self.boss
        for k in ('TRADE', 'ATTEND', 'PAYROLL'):
            fs.close_period('202704', u, kind=k)
        StockBalance.objects.filter(item=self.f['pen']).update(amount=1)
        with self.assertRaisesMessage(BusinessError, '장부와 업무 데이터가 맞지 않아'):
            fs.close_period('202704', u, kind='BOOKS')
