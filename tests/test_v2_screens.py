"""2권 화면: 역할별 사용자로 장마다 한 번씩 끝까지 눌러 보고, 권한 없는 사람은 막히는지 본다."""
import datetime as dt

from django.core.management import call_command
from django.test import TestCase
from django.urls import get_resolver, reverse

from accounts.models import Department, User
from approval.models import ApprovalDoc
from inventory.doc_services import adjust
from masters.models import Item, Partner, Warehouse


PW = 'demo-pass-2027'


def seed_stock(item, wh, qty, cost, user):
    adjust(wh, dt.date(2026, 11, 1), 'FOUND', [(item, qty, cost)], user)


class ScreenTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_demo', password=PW, verbosity=0)
        cls.u = {u.username: u for u in User.objects.all()}
        cls.wh = Warehouse.objects.get(code='W1')
        cls.item = Item.objects.get(code='P001')
        cls.v1 = Partner.objects.get(code='V001')

    def go(self, user):
        self.client.force_login(self.u[user])

    def post(self, name, /, *args, ok=None, bad=None, **data):
        """보내고 따라간 화면에 ok(또는 거부 이유 bad) 글이 보이는지."""
        r = self.client.post(reverse(name, args=args), data, follow=True)
        self.assertEqual(r.status_code, 200)
        if ok or bad:
            self.assertContains(r, ok or bad)
        return r

    def lines(self, *rows, extra=5):
        d = {'form-TOTAL_FORMS': extra, 'form-INITIAL_FORMS': 0}
        for i, row in enumerate(rows):
            d |= {f'form-{i}-{k}': v for k, v in row.items()}
        return d

    def approve(self, *users):
        """가장 최근 결재를 차례대로 승인한다. 결재 화면에 내용이 보이는지도 확인."""
        doc = ApprovalDoc.objects.latest('id')
        for u in users:
            self.go(u)
            self.assertContains(self.client.get(reverse('approval_detail', args=[doc.pk])), '승인</button>')
            self.post('approval_act', doc.pk, 'approve', ok='승인했습니다')
        return doc

    # ---- 권한 ----

    def test_every_book2_screen_is_guarded(self):
        """2권 화면 전부: 로그인 안 하면 로그인으로, 권한이 하나도 없는 직원은 403 또는 404."""
        User.objects.create_user('nobody', password=PW)
        free = {'delegation_list', 'delegation_new', 'overtime_list', 'overtime_new', 'leave_list', 'leave_new'}
        free404 = {'attendance_person', 'overtime_detail', 'leave_detail'}
        post_only_self = {'overtime_submit', 'leave_submit'}
        names = [p for p in get_resolver().url_patterns if getattr(p, 'name', None)]
        start = [p.name for p in names].index('dept_tree')
        pk = self.u['kim'].pk
        for p in names[start:]:
            kw = {k: ('x' if k == 'action' else pk) for k in p.pattern.converters}
            url = reverse(p.name, kwargs=kw)
            with self.subTest(p.name):
                self.client.logout()
                self.assertIn(self.client.get(url).status_code, (302, 405))
                self.client.force_login(User.objects.get(username='nobody'))
                want = ((200, 302) if p.name in free else (404,) if p.name in free404 else
                        (405,) if p.name in post_only_self else (403, 405))
                self.assertIn(self.client.get(url).status_code, want)
                if want == (403, 405):
                    self.assertEqual(self.client.post(url).status_code, 403)

    def test_lists_open_for_their_role(self):
        for user, names in {
            'seo': ['dept_tree'],
            'choi': [],
            'han': [],
        }.items():
            self.go(user)
            for n in names:
                with self.subTest(n):
                    self.assertEqual(self.client.get(reverse(n)).status_code, 200)
    # ---- 4·5장 ----

    def test_department_tree(self):
        self.go('seo')
        hq, buy = Department.objects.get(code='HQ'), Department.objects.get(code='BUY')
        self.post('dept_new', ok='구매1팀', code='BUY1', name='구매1팀', parent=buy.pk, is_active='on')
        self.post('dept_edit', buy.pk, bad='자기 아래 부서', code='BUY', name='구매팀',
                  parent=Department.objects.get(code='BUY1').pk, is_active='on')
        buy.refresh_from_db()
        self.assertEqual(buy.parent, hq)
        self.post('dept_edit', buy.pk, bad='사용 중지할 수 없습니다', code='BUY', name='구매팀', parent=hq.pk)
