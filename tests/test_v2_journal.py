"""2권 11장: 복식부기와 회계 전환."""
import datetime as dt
import threading
from decimal import Decimal

from django.db import IntegrityError, InternalError, connection, transaction
from django.db.utils import DatabaseError
from django.test import TestCase, TransactionTestCase

from accounting import services as acc
from accounting.models import Account, JournalEntry, JournalLine
from common.services import BusinessError
from finance import services as fs
from finance.models import PartnerOpeningBalance
from inventory.models import StockOpening
from inventory.services import post_openings
from .factories import D, base


class JournalTest(TestCase):
    def setUp(self):
        self.f = base()
        self.u = self.f['u1']

    def test_post_and_balance(self):
        e = acc.create_entry(D, [('830', 55000, 0, None, '복사지'), ('103', 0, 55000, None, '')], self.u)
        self.assertEqual(e.status, 'POSTED')
        self.assertEqual((acc.balance('830'), acc.balance('103')), (55000, -55000))

    def test_unbalanced_rejected_in_code(self):
        with self.assertRaisesMessage(BusinessError, '다릅니다'):
            acc.create_entry(D, [('830', 55000, 0, None, ''), ('103', 0, 50000, None, '')], self.u)

    def test_unbalanced_rejected_by_db(self):
        """코드를 거치지 않고 줄을 넣어도, 확정 상태로 COMMIT 하려는 순간 DB 가 거부한다."""
        a103, a830 = Account.objects.get(code='103'), Account.objects.get(code='830')
        with self.assertRaisesMessage(IntegrityError, '차변 100, 대변 90'):
            with transaction.atomic():
                e = JournalEntry.objects.create(doc_no='JE-X', entry_date=D)          # 작성 중일 때는 안 맞아도 된다
                JournalLine.objects.create(entry=e, account=a830, debit=100)
                JournalLine.objects.create(entry=e, account=a103, credit=90)
                JournalEntry.objects.filter(pk=e.pk).update(status='POSTED')
                with connection.cursor() as c:
                    c.execute('SET CONSTRAINTS ALL IMMEDIATE')   # 시험 안에서 COMMIT 시점 검사를 앞당긴다

    def test_posted_is_immutable(self):
        e = acc.create_entry(D, [('830', 1000, 0, None, ''), ('103', 0, 1000, None, '')], self.u)
        with self.assertRaises(IntegrityError), transaction.atomic():
            JournalLine.objects.filter(entry=e, debit__gt=0).update(debit=2000)
        with self.assertRaises(IntegrityError), transaction.atomic():
            JournalEntry.objects.filter(pk=e.pk).update(memo='고침')
        with self.assertRaises(IntegrityError), transaction.atomic():
            JournalLine.objects.create(entry=e, account=Account.objects.get(code='830'), debit=1)

    def test_reverse(self):
        e = acc.create_entry(D, [('830', 1000, 0, None, ''), ('103', 0, 1000, None, '')], self.u)
        acc.reverse_entry(e.pk, D, self.u)
        self.assertEqual((acc.balance('830'), acc.balance('103')), (0, 0))
        with self.assertRaisesMessage(BusinessError, '이미 역분개'):
            acc.reverse_entry(e.pk, D, self.u)

    def test_closed_month(self):
        fs.close_period('202703', self.u)            # 업무 마감만으로는 결산 분개를 막지 않는다(13장)
        acc.create_entry(D, [('830', 1000, 0, None, '결산 조정'), ('103', 0, 1000, None, '')], self.u)
        for k in ('ATTEND', 'PAYROLL', 'BOOKS'):
            fs.close_period('202703', self.u, kind=k)
        with self.assertRaisesMessage(BusinessError, '마감된 기간'):
            acc.create_entry(D, [('830', 1000, 0, None, ''), ('103', 0, 1000, None, '')], self.u)


class OpenBooksTest(TestCase):
    def setUp(self):
        self.f = f = base()
        StockOpening.objects.create(item=f['pen'], warehouse=f['wh'], qty=100, unit_cost=Decimal('450'),
                                    created_by=f['u1'], updated_by=f['u1'])
        with transaction.atomic():
            post_openings(f['u1'])
        PartnerOpeningBalance.objects.create(partner=f['seller'], kind='RECV', amount=330000, as_of=D,
                                             created_by=f['u1'], updated_by=f['u1'])
        PartnerOpeningBalance.objects.create(partner=f['buyer'], kind='PAY', amount=110000, as_of=D,
                                             created_by=f['u1'], updated_by=f['u1'])

    def test_opening_entry(self):
        start = dt.date(2027, 4, 1)
        e = acc.open_books(start, 1_000_000, self.f['u1'], capital=500_000)
        self.assertEqual(acc.balance('103'), 1_000_000)
        self.assertEqual(acc.balance('108', partner=self.f['seller']), 330000)
        self.assertEqual(acc.balance('251'), -110000)
        self.assertEqual(acc.balance('146'), 45000)
        # 자산 1,375,000 - 부채 110,000 - 자본금 500,000 = 765,000 이 이월이익잉여금
        self.assertEqual(acc.balance('375'), -765000)
        self.assertEqual(acc.book_start(), start)
        with self.assertRaisesMessage(BusinessError, '이미 기초잔액'):
            acc.open_books(start, 0, self.f['u1'])
        self.assertEqual(e.source_type, 'OPENING')

    def test_refuses_when_later_trades_exist(self):
        fs.record_payment('IN', self.f['seller'], dt.date(2027, 4, 2), 1000, self.f['u1'])
        with self.assertRaisesMessage(BusinessError, '전환일 이후'):
            acc.open_books(dt.date(2027, 4, 1), 0, self.f['u1'])


class AddLineWhilePostingTest(TransactionTestCase):
    """확정하는 중인 전표에 다른 사람이 줄을 끼워 넣으면, 확정이 끝난 뒤 거부된다(FOR SHARE 잠금)."""

    def test_insert_waits_then_fails(self):
        from accounting.chart import ensure_chart
        ensure_chart()          # TransactionTestCase 는 앞 시험이 표를 비워 둘 수 있다
        f = base()
        e = acc.create_entry(D, [('830', 1000, 0, None, ''), ('103', 0, 1000, None, '')], f['u1'], post=False)
        a830 = Account.objects.get(code='830')
        posted, errors = threading.Event(), []

        def poster():
            try:
                with transaction.atomic():
                    acc.post_entry(e.pk, f['u1'])
                    posted.set()
                    import time
                    time.sleep(0.5)          # 확정은 했지만 아직 COMMIT 전
            finally:
                connection.close()

        def inserter():
            try:
                posted.wait(5)
                JournalLine.objects.create(entry=e, account=a830, debit=1)   # 잠금을 기다렸다가 확정 상태를 본다
            except DatabaseError as ex:
                errors.append(str(ex))
            finally:
                connection.close()

        ts = [threading.Thread(target=poster), threading.Thread(target=inserter)]
        [t.start() for t in ts]
        [t.join(10) for t in ts]
        self.assertEqual(len(errors), 1)
        self.assertIn('줄을 더할 수 없습니다', errors[0])
        self.assertEqual(JournalLine.objects.filter(entry=e).count(), 2)
