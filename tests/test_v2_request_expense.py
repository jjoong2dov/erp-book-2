"""2권 8장: 구매 요청과 지출 결의."""
import threading

from django.db import IntegrityError, connection, transaction
from django.test import TestCase, TransactionTestCase

from approval import services as ap
from approval.models import ApprovalDoc
from common.services import BusinessError
from finance import services as fs
from finance.models import Payment
from purchase import request_services as rs
from purchase import services as ps
from .factories import D, base


def approved_request(f, qty=100):
    r = rs.create_request(D, [(f['pen'], qty, 500), (f['note'], 20, 1200)], f['u1'])
    doc = ap.submit_doc('PR', r.pk, [f['u2']], f['u1'])
    ap.approve(doc.pk, f['u2'])
    r.refresh_from_db()
    return r


class RequestTest(TestCase):
    def setUp(self):
        self.f = base()

    def test_request_to_order(self):
        r = approved_request(self.f)
        self.assertEqual((r.status, r.est_total), ('APPROVED', 74000))
        pen_l, note_l = r.lines.order_by('line_no')
        po1 = rs.convert_to_order(r.pk, self.f['buyer'], [(pen_l, 60, 480)], self.f['u2'], D)
        self.assertEqual(po1.lines.get().request_line, pen_l)
        with self.assertRaisesMessage(BusinessError, '남은 요청 수량(40)'):
            rs.convert_to_order(r.pk, self.f['buyer'], [(pen_l, 41, 480)], self.f['u2'], D)
        rs.convert_to_order(r.pk, self.f['buyer'], [(pen_l, 40, 480), (note_l, 20, 1200)], self.f['u2'], D)
        r.refresh_from_db()
        self.assertEqual(r.status, 'CLOSED')
        ps.cancel_order(po1.pk, self.f['u2'])                         # 발주를 취소하면
        r.refresh_from_db()
        pen_l.refresh_from_db()
        self.assertEqual((r.status, pen_l.ordered_qty), ('APPROVED', 40))   # 요청 수량이 돌아온다

    def test_unapproved_request_cannot_convert(self):
        r = rs.create_request(D, [(self.f['pen'], 10, 500)], self.f['u1'])
        with self.assertRaisesMessage(BusinessError, '작성 상태'):
            rs.convert_to_order(r.pk, self.f['buyer'], [(r.lines.get(), 10, 500)], self.f['u2'], D)

    def test_ordered_qty_guarded_by_db(self):
        r = approved_request(self.f)
        with self.assertRaises(IntegrityError), transaction.atomic():
            r.lines.filter(line_no=1).update(ordered_qty=101)

    def test_approval_target_one_kind(self):
        r = approved_request(self.f)
        po = ps.create_order(self.f['buyer'], D, [(self.f['pen'], 1, 1)], self.f['u1'])
        with self.assertRaises(IntegrityError), transaction.atomic():
            ApprovalDoc.objects.create(kind='PR', request=r, order=po, title='둘 다', drafter=self.f['u1'])


class ExpenseTest(TestCase):
    def setUp(self):
        self.f = base()

    def test_expense_flow_and_balance(self):
        e = fs.create_expense(D, self.f['buyer'], '사무실 수리비', 330000, self.f['u1'])
        with self.assertRaisesMessage(BusinessError, '작성 상태의 지출 결의는'):
            fs.pay_expense(e.pk, D, self.f['u2'])
        doc = ap.submit_doc('EX', e.pk, [self.f['u2']], self.f['u1'])
        ap.approve(doc.pk, self.f['u2'])
        before = fs.partner_balance(self.f['buyer'])['payable']
        p = fs.pay_expense(e.pk, D, self.f['u2'])
        self.assertEqual((p.purpose, p.amount), ('EXPENSE', 330000))
        self.assertEqual(fs.partner_balance(self.f['buyer'])['payable'], before)   # 매입 미지급금과 섞이지 않음
        with self.assertRaisesMessage(BusinessError, '지급 완료 상태'):
            fs.pay_expense(e.pk, D, self.f['u2'])

    def test_expense_payment_cannot_be_allocated(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Payment.objects.create(doc_no='X1', kind='OUT', partner=self.f['buyer'], paid_date=D, amount=10,
                                   allocated=10, purpose='EXPENSE')


class ConcurrentConvertTest(TransactionTestCase):
    """두 구매 담당이 같은 요청 줄 100개 중 70개씩 동시에 발주로 바꾸면 한 명만 성공."""

    def test_one_wins(self):
        f = base()
        r = approved_request(f)
        pen_l = r.lines.get(line_no=1)
        start, ok, errors = threading.Barrier(2), [], []

        def go(user):
            try:
                start.wait(5)
                rs.convert_to_order(r.pk, f['buyer'], [(pen_l, 70, 480)], user, D)
                ok.append(user.username)
            except BusinessError as e:
                errors.append(str(e))
            finally:
                connection.close()

        ts = [threading.Thread(target=go, args=(u,)) for u in (f['u1'], f['u2'])]
        [t.start() for t in ts]
        [t.join(10) for t in ts]
        pen_l.refresh_from_db()
        self.assertEqual((len(ok), len(errors), pen_l.ordered_qty), (1, 1, 70))
