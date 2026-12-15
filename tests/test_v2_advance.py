"""2권 10장: 선입금·선지급."""
import threading

from django.db import IntegrityError, connection, transaction
from django.test import TestCase, TransactionTestCase

from common.services import BusinessError
from finance import services as fs
from finance.models import Payment, PaymentAllocation, TradeVoucher
from .factories import D, base


def voucher(f, total=110000):
    return TradeVoucher.objects.create(doc_no='TV-1', kind='SALES', partner=f['seller'], voucher_date=D,
                                       source_type='SHIPMENT', source_id=1, supply_amount=total * 10 // 11,
                                       vat=total - total * 10 // 11, total=total, created_by=f['u1'])


class AdvanceTest(TestCase):
    def setUp(self):
        self.f = base()

    def test_advance_then_allocate_then_refund(self):
        f = self.f
        p = fs.record_payment('IN', f['seller'], D, 200000, f['u1'])          # 전표 전에 먼저 받은 돈
        self.assertEqual(fs.advances(f['seller'])['received'], 200000)
        self.assertEqual(fs.partner_balance(f['seller'])['receivable'], -200000)   # 음수 = 선수금
        v = voucher(f)
        fs.allocate(p.pk, v.pk, 110000, f['u1'])
        self.assertEqual(fs.advances(f['seller'])['received'], 90000)
        fs.refund(p.pk, 90000, D, f['u1'])                                    # 남은 돈은 돌려준다
        self.assertEqual(fs.advances(f['seller'])['received'], 0)
        self.assertEqual(fs.partner_balance(f['seller'])['receivable'], 0)
        with self.assertRaisesMessage(BusinessError, '남은 결제 금액(0원)'):
            fs.allocate(p.pk, v.pk, 1, f['u1'])

    def test_unallocate_keeps_history(self):
        f = self.f
        p = fs.record_payment('IN', f['seller'], D, 110000, f['u1'])
        v = voucher(f)
        fs.allocate(p.pk, v.pk, 110000, f['u1'])
        a = PaymentAllocation.objects.get()
        fs.unallocate(a.pk, D, f['u1'])
        p.refresh_from_db()
        v.refresh_from_db()
        self.assertEqual((p.allocated, v.paid, PaymentAllocation.objects.count()), (0, 0, 2))
        with self.assertRaisesMessage(BusinessError, '이미 취소한'):
            fs.unallocate(a.pk, D, f['u1'])

    def test_refund_payment_cannot_be_allocated(self):
        f = self.f
        p = fs.record_payment('IN', f['seller'], D, 1000, f['u1'])
        r = fs.refund(p.pk, 1000, D, f['u1'])
        with self.assertRaisesMessage(BusinessError, '거래 대금이 아닌'):
            fs.allocate(r.pk, voucher(f).pk, 1, f['u1'])

    def test_db_guards(self):
        f = self.f
        p = fs.record_payment('IN', f['seller'], D, 1000, f['u1'])
        with self.assertRaises(IntegrityError), transaction.atomic():
            Payment.objects.filter(pk=p.pk).update(refunded=1001)
        with self.assertRaises(IntegrityError), transaction.atomic():
            PaymentAllocation.objects.create(payment=p, voucher=voucher(f), amount=-5)   # 원래 줄 없는 음수


class AllocateAndRefundTogetherTest(TransactionTestCase):
    """선입금 100,000 원을 한 사람은 전표에 100,000, 한 사람은 환급 100,000 — 동시에 해도 하나만 된다."""

    def test_one_wins(self):
        f = base()
        p = fs.record_payment('IN', f['seller'], D, 100000, f['u1'])
        v = voucher(f, 100000)
        start, ok, errors = threading.Barrier(2), [], []

        def go(what):
            try:
                start.wait(5)
                if what == 'alloc':
                    fs.allocate(p.pk, v.pk, 100000, f['u1'])
                else:
                    fs.refund(p.pk, 100000, D, f['u2'])
                ok.append(what)
            except BusinessError as e:
                errors.append(str(e))
            finally:
                connection.close()

        ts = [threading.Thread(target=go, args=(w,)) for w in ('alloc', 'refund')]
        [t.start() for t in ts]
        [t.join(10) for t in ts]
        p.refresh_from_db()
        self.assertEqual((len(ok), len(errors), p.allocated + p.refunded), (1, 1, 100000))
