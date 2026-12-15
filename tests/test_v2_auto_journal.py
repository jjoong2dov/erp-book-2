"""2권 12장: 거래에서 분개 만들기."""
import datetime as dt
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.test import TestCase

from accounting import services as acc
from accounting.models import BookSetup, JournalEntry, JournalLine
from approval import services as ap
from common.services import BusinessError
from finance import services as fs
from finance.models import TradeVoucher
from inventory import doc_services as ds
from inventory.models import StockBalance, StockOpening
from inventory.services import post_openings
from purchase import services as ps
from sales import services as ss
from .factories import base

START = dt.date(2027, 4, 1)


def day(d):
    return dt.date(2027, 4, d)


class AutoJournalTest(TestCase):
    def setUp(self):
        self.f = f = base()
        StockOpening.objects.create(item=f['pen'], warehouse=f['wh'], qty=20, unit_cost=Decimal('450'),
                                    created_by=f['u1'], updated_by=f['u1'])
        with transaction.atomic():
            post_openings(f['u1'])
        acc.open_books(START, 1_000_000, f['u1'])

    def books_match(self):
        """장부(분개)와 업무 데이터가 같은 숫자를 말하는가 — 13장 대사의 미리 보기."""
        f = self.f
        stock = StockBalance.objects.aggregate(a=Sum('amount'))['a']
        self.assertEqual(acc.balance('146'), stock)
        self.assertEqual(acc.balance('108', partner=f['seller']), fs.partner_balance(f['seller'])['receivable'])
        self.assertEqual(-acc.balance('251', partner=f['buyer']), fs.partner_balance(f['buyer'])['payable'])
        t = JournalLine.objects.filter(entry__status='POSTED').aggregate(d=Sum('debit'), c=Sum('credit'))
        self.assertEqual(t['d'], t['c'])

    def test_month_of_trades(self):
        f, kim, lee = self.f, self.f['u1'], self.f['u2']
        po = ps.create_order(f['buyer'], day(2), [(f['pen'], 100, 500)], kim)
        doc = ap.submit(po.pk, [lee], kim)
        ap.approve(doc.pk, lee)
        r = ps.create_receipt(po.pk, f['wh'], day(3), [(po.lines.get(), 100)], kim)
        ps.confirm_receipt(r.pk, kim)
        e = JournalEntry.objects.get(source_type='RECEIPT', source_id=r.pk)
        self.assertEqual(sorted((l.account.code, l.debit, l.credit) for l in e.lines.all()),
                         [('135', 5000, 0), ('146', 50000, 0), ('251', 0, 55000)])
        so = ss.create_order(f['seller'], day(5), [(f['pen'], 30, 900)], kim)
        ss.confirm_order(so.pk, kim)
        s = ss.create_shipment(so.pk, f['wh'], day(6), [(so.lines.get(), 30)], kim)
        ss.confirm_shipment(s.pk, kim)
        e = JournalEntry.objects.get(source_type='SHIPMENT', source_id=s.pk)
        got = {l.account.code: (l.debit, l.credit) for l in e.lines.all()}
        self.assertEqual(got['108'], (29700, 0))
        self.assertEqual((got['401'], got['255']), ((0, 27000), (0, 2700)))
        self.assertEqual(got['451'][0], got['146'][1])               # 매출원가 = 상품 감소
        sr = ds.create_sales_return(f['seller'], f['wh'], day(8), [(s.lines.get(), 3)], '불량', kim)
        ds.confirm_return(sr.pk, kim)
        pr = ds.create_purchase_return(f['buyer'], f['wh'], day(9), [(r.lines.get(), 5)], '오배송', kim)
        ds.confirm_return(pr.pk, kim)
        ds.adjust(f['wh'], day(10), 'BROKEN', [(f['pen'], -2, None)], kim)
        p = fs.record_payment('IN', f['seller'], day(20), 20000, kim)
        fs.allocate(p.pk, TradeVoucher.objects.get(source_type='SHIPMENT').pk, 20000, kim)
        fs.record_payment('OUT', f['buyer'], day(25), 30000, kim)
        e2 = fs.create_expense(day(26), f['buyer'], '복합기 수리', 88000, kim, account_code='820')
        d2 = ap.submit_doc('EX', e2.pk, [lee], kim)
        ap.approve(d2.pk, lee)
        fs.pay_expense(e2.pk, day(27), lee)
        self.assertEqual(acc.balance('820'), 88000)
        self.books_match()
        self.assertEqual(acc.balance('103'), 1_000_000 + 20000 - 30000 - 88000)

    def test_before_start_not_journaled(self):
        f = self.f
        JournalEntry.objects.all().count()
        n = JournalEntry.objects.count()
        fs.record_payment('IN', f['seller'], dt.date(2027, 3, 31), 1000, f['u1'])   # 전환일 전 날짜
        self.assertEqual(JournalEntry.objects.count(), n)

    def test_one_entry_per_source(self):
        f = self.f
        p = fs.record_payment('IN', f['seller'], day(2), 1000, f['u1'])
        with self.assertRaises(IntegrityError), transaction.atomic():
            acc.create_entry(day(2), [('103', 1, 0, None, ''), ('108', 0, 1, f['seller'], '')], f['u1'],
                             source_type='PAYMENT', source_id=p.pk)

    def test_found_and_lost_are_not_netted(self):
        f = self.f
        ds.adjust(f['wh'], day(3), 'COUNT', [(f['pen'], -2, None), (f['note'], 1, 900)], f['u1'])
        e = JournalEntry.objects.get(source_type='ADJUST')
        self.assertEqual(sorted((l.account.code, l.debit, l.credit) for l in e.lines.all() if l.account.code != '146'),
                         [('907', 0, 900), ('959', 900, 0)])

    def test_open_books_refuses_stock_moves_after_start(self):
        opening = JournalEntry.objects.get(source_type='OPENING')
        BookSetup.objects.all().delete()
        with self.assertRaisesMessage(BusinessError, '남아 있습니다'):
            acc.open_books(START, 1_000_000, self.f['u1'])
        acc.reverse_entry(opening.pk, START, self.f['u1'])
        with self.assertRaisesMessage(BusinessError, '시작일 앞 날짜로'):           # 역분개했어도 시작일부터의 전표면 거부
            acc.open_books(START, 1_000_000, self.f['u1'])
        may = dt.date(2027, 5, 1)
        ds.adjust(self.f['wh'], may, 'BROKEN', [(self.f['pen'], -1, None)], self.f['u1'])
        with self.assertRaisesMessage(BusinessError, '전환일 이후'):
            acc.open_books(may, 1_000_000, self.f['u1'])

    def test_no_entry_before_start(self):
        with self.assertRaisesMessage(BusinessError, '장부 시작일'):
            acc.create_entry(dt.date(2027, 3, 31), [('831', 100, 0, None, ''), ('103', 0, 100, None, '')], self.f['u1'])
