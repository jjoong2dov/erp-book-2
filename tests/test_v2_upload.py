"""2권 19장: 기초잔액 업로드와 운영 점검."""
import datetime as dt
import io
import os
import tempfile
import threading
from pathlib import Path

from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, TransactionTestCase
from openpyxl import Workbook

from accounting import services as acc
from accounts.models import User
from common import upload as up
from common.management.commands.daily_check import problems
from common.models import UploadBatch
from common.services import BusinessError
from finance.models import PartnerOpeningBalance
from finance.services import partner_balance
from inventory.models import StockBalance, StockLedger

from .factories import base

DAY = dt.date(2027, 3, 31)
GOOD = [('재고', 'P001', 'W1', 20, '450.5', None), ('재고', 'N001', 'W1', '1,000', 1200, None),
        (None, None, None, None, None, None), ('미수금', 'C001', None, None, None, 50000),
        ('미지급금', 'V001', None, None, None, '33,000')]


def xlsx(rows, head=None):
    wb = Workbook()
    for r in [head or up.HEADERS, *rows]:
        wb.active.append(list(r))
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


class UploadTest(TestCase):
    def setUp(self):
        self.f = base()
        self.u = self.f['u1']

    def start(self, rows):
        return up.start_upload('기초.xlsx', xlsx(rows), DAY, self.u)

    def errors(self, *rows):
        return {c['no']: ' '.join(c['errors']) for c in up.validate(self.start(rows).rows, self.u) if c['errors']}

    def test_only_my_warehouse(self):
        from accounts.models import DataScope
        from masters.models import WarehouseAccess, Warehouse
        DataScope.objects.update_or_create(user=self.u, defaults={'scope': 'DEPT'})
        WarehouseAccess.objects.create(user=self.u, warehouse=Warehouse.objects.create(code='W2', name='둘째 창고'))
        self.assertIn('맡지 않은 창고', self.errors(GOOD[0])[2])
        other = up.start_upload('남의.xlsx', xlsx(GOOD), DAY, self.f['u2'])          # 남이 올린 다른 창고의 자료는 볼 수 없다
        self.u.user_permissions.add(*Permission.objects.filter(codename__in=['add_stockopening', 'add_partneropeningbalance']))
        self.client.force_login(self.u)
        self.assertEqual(self.client.get(f'/opening/{other.pk}/').status_code, 404)

    def test_preview_then_confirm(self):
        b = self.start(GOOD)
        s = up.summary(up.validate(b.rows, self.u))
        self.assertEqual(s, dict(rows=4, bad=0, stock=9_010 + 1_200_000, recv=50_000, pay=33_000))
        self.assertFalse(StockLedger.objects.exists())                       # 미리 보기는 아무것도 바꾸지 않는다
        up.confirm_upload(b.pk, self.u)
        self.assertEqual(StockBalance.objects.get(item=self.f['pen']).amount, 9_010)
        self.assertEqual(partner_balance(self.f['seller'])['receivable'], 50_000)
        with self.assertRaisesMessage(BusinessError, '이미 확정한 업로드'):
            up.confirm_upload(b.pk, self.u)

    def test_all_problems_listed(self):
        e = self.errors(('재고', 'X999', 'W9', 0, '1.23456', None), ('재고', 123, 'W1', '=1+1', 10, 5),
                        ('미수', 'C001', None, None, None, 1), ('미수금', 'C001', 'W1', None, None, '십만'),
                        ('재고', 'P001', 'W1', 1, 1, None), ('재고', 'P001', 'W1', 2, 1, None))
        self.assertIn('없는 품목', e[2])
        self.assertIn('없거나 쓰지 않거나 맡지 않은 창고', e[2])
        self.assertIn('소수는 4자리', e[2])
        self.assertIn('앞자리 0', e[3])
        self.assertIn('수식', e[3])
        self.assertIn('구분은', e[4])
        self.assertIn('0보다 큰 숫자가 아닙니다(십만)', e[5])
        self.assertNotIn(6, e)
        self.assertIn('6번째 줄과 겹칩니다', e[7])

    def test_wrong_commas_and_huge_amount(self):
        e = self.errors(('재고', 'P001', 'W1', '1,5', '1,,000', None), ('재고', 'N001', 'W1', '10000000000000', 10000, None))
        self.assertIn('수량: 0보다 큰 숫자가 아닙니다(1,5)', e[2])
        self.assertIn('단가: 0보다 큰 숫자가 아닙니다(1,,000)', e[2])
        self.assertIn('너무 큽니다', e[3])

    def test_one_bad_row_blocks_all(self):
        b = self.start([*GOOD, ('재고', 'X999', 'W1', 1, 1, None)])
        with self.assertRaisesMessage(BusinessError, '문제가 있는 줄이 1개'):
            up.confirm_upload(b.pk, self.u)
        self.assertFalse(PartnerOpeningBalance.objects.exists())

    def test_rechecked_at_confirm(self):
        """미리 보기가 깨끗해도, 그사이 다른 파일이 먼저 들어갔으면 막힌다."""
        a, b = self.start(GOOD), self.start(GOOD[:1])
        up.confirm_upload(a.pk, self.u)
        with self.assertRaisesMessage(BusinessError, '문제가 있는 줄이 1개'):
            up.confirm_upload(b.pk, self.u)

    def test_bad_files(self):
        for data, msg in ((b'not excel', '읽지 못했습니다'), (xlsx([], ['코드', '수량']), '첫 줄 제목'),
                          (xlsx([]), '내용이 있는 줄이 없습니다')):
            with self.assertRaisesMessage(BusinessError, msg):
                up.start_upload('x.xlsx', data, DAY, self.u)

    def test_blocked_after_books_open(self):
        b = self.start(GOOD)
        acc.open_books(dt.date(2027, 4, 1), 1000, self.u)
        with self.assertRaisesMessage(BusinessError, '회계 전환'):
            up.confirm_upload(b.pk, self.u)

    def test_screens(self):
        self.client.force_login(self.u)
        self.assertEqual(self.client.get('/opening/').status_code, 403)
        self.client.force_login(User.objects.create_superuser('root', password='pw-12345678'))
        self.assertEqual(self.client.get('/opening/template/').status_code, 200)
        r = self.client.post('/opening/', dict(as_of='2027-03-31', file=SimpleUploadedFile('a.xlsx', xlsx(GOOD))), follow=True)
        self.assertContains(r, '4줄 모두 확정')
        b = UploadBatch.objects.get()
        self.assertEqual(self.client.get(f'/opening/{b.pk}/confirm/').status_code, 405)
        self.assertContains(self.client.post(f'/opening/{b.pk}/confirm/', follow=True), '기초잔액을 모두 넣었습니다')

    def test_daily_check(self):
        up.confirm_upload(self.start(GOOD).pk, self.u)
        acc.open_books(dt.date(2027, 4, 1), 1000, self.u)
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(problems(d), ['백업 파일이 없습니다.'])
            p = Path(d) / 'db-20270401-013000.dump'
            p.write_bytes(b'x')
            self.assertEqual(problems(d), [])
            os.utime(p, (1, 1))
            self.assertIn('하루가 넘었습니다', problems(d)[0])
        StockBalance.objects.filter(item=self.f['pen']).update(amount=1)
        self.assertEqual(len(problems()), 2)                                 # 재고 대사와 장부 대사 둘 다 잡는다


class UploadRaceTest(TransactionTestCase):
    def test_same_batch_confirmed_twice_at_once(self):
        f = base()
        b = up.start_upload('a.xlsx', xlsx(GOOD), DAY, f['u1'])
        gate, out = threading.Barrier(2), []

        def work():
            try:
                gate.wait(10)
                up.confirm_upload(b.pk, f['u1'])
                out.append('ok')
            except BusinessError:
                out.append('거부')
            finally:
                connection.close()
        ts = [threading.Thread(target=work) for _ in range(2)]
        [t.start() for t in ts]
        [t.join(30) for t in ts]
        self.assertEqual(sorted(out), ['ok', '거부'])
        self.assertEqual(StockLedger.objects.count(), 2)
