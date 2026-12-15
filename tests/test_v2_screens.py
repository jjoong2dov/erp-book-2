"""2권 화면: 역할별 사용자로 장마다 한 번씩 끝까지 눌러 보고, 권한 없는 사람은 막히는지 본다."""
import datetime as dt

from django.core.management import call_command
from django.test import TestCase
from django.urls import get_resolver, reverse
from django.utils import timezone

from accounting.models import JournalEntry
from accounts.models import Department, User
from approval import services as ap
from approval.models import ApprovalDoc, ApprovalRule
from finance import services as fs
from finance.models import Expense, Payment, PaymentAllocation, PeriodClose
from hr import attendance as at, services as hs
from hr.models import DailyAttendance, Employee, Holiday, LeaveGrant, LeaveRequest
from inventory.doc_services import adjust
from inventory.models import AssemblyOrder, StockTransfer
from masters.models import Item, Partner, Warehouse
from payroll import confirm as cf
from payroll.models import PayrollRun
from purchase import services as ps
from purchase.models import PurchaseOrder, PurchaseRequest

from .payroll_rates import test_profile, test_rates

PW = 'demo-pass-2027'


def seed_stock(item, wh, qty, cost, user):
    adjust(wh, dt.date(2026, 11, 1), 'FOUND', [(item, qty, cost)], user)


class ScreenTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_demo', password=PW, verbosity=0)
        cls.u = {u.username: u for u in User.objects.all()}
        cls.emp = {e.user.username: e for e in Employee.objects.all()}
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
        pk = self.emp['kim'].pk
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
            'seo': ['dept_tree', 'employee_list', 'holiday_list', 'rule_list', 'approver_change', 'attendance_month', 'leave_balance',
                    'payroll_list', 'pay_list', 'adjust_list', 'payrule_list', 'punch_new', 'overtime_list', 'leave_list'],
            'choi': ['journal_list', 'trial_balance', 'income', 'position', 'reconcile', 'books_open', 'expense_list'],
            'han': ['transfer_list', 'bom_list', 'assembly_list', 'request_list'],
        }.items():
            self.go(user)
            for n in names:
                with self.subTest(n):
                    self.assertEqual(self.client.get(reverse(n)).status_code, 200)
        self.assertEqual(self.client.get(reverse('trial_balance') + '?m=엉뚱').status_code, 403)     # han 은 회계를 못 본다
        self.go('choi')
        self.assertEqual(self.client.get(reverse('trial_balance') + '?m=엉뚱').status_code, 200)

    def test_menu_follows_permission(self):
        self.go('park')
        r = self.client.get('/')
        self.assertContains(r, reverse('leave_list'))
        self.assertNotContains(r, reverse('payroll_list'))
        self.assertNotContains(r, reverse('trial_balance'))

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

    def test_hire_move_retire_holiday(self):
        self.go('seo')
        logi, sales = (Department.objects.get(code=c).pk for c in ('LOGI', 'SALES'))
        data = dict(emp_no='E050', name='신입', department=logi, hire_date='2026-03-02', schedule=self.emp['kim'].schedule_id)
        self.post('employee_new', ok='E050 신입', **data)
        self.post('employee_new', bad='이미 있는 값', **data)
        e = Employee.objects.get(emp_no='E050')
        self.post('employee_move', e.pk, bad='옮길 부서를 고르세요', kind='MOVE', start='2026-06-01')
        self.post('employee_move', e.pk, ok='영업팀', kind='MOVE', department=sales, start='2026-06-01')
        self.post('employee_move', e.pk, ok='개인 사정', kind='ABSENCE', start='2026-07-01', end='2026-07-10', reason='개인 사정')
        self.post('employee_retire', e.pk, bad='날짜를 고르세요', day='')
        self.post('employee_retire', e.pk, ok='퇴사 처리했습니다', day='2026-08-31')
        self.post('holiday_new', ok='창립 기념일', day='2026-09-09', name='창립 기념일', kind='COMPANY')
        self.post('holiday_new', bad='이미 등록한', day='2026-09-09', name='두 번', kind='COMPANY')
        self.assertEqual(Holiday.objects.filter(day='2026-09-09').count(), 1)

    # ---- 7장 ----

    def test_po_line_by_rule(self):
        po = ps.create_order(self.v1, dt.date(2026, 3, 2), [(self.item, 10, 500)], self.u['kim'])
        self.go('kim')
        self.assertContains(self.client.get(reverse('po_detail', args=[po.pk])), '1번 결재자')    # 규칙 없음: 1권처럼 고른다
        self.go('seo')
        self.post('rule_new', kind='PO', name='발주 전부', min_amount=0, who1='TEAM_HEAD', who2='', who3='')
        self.go('kim')
        self.assertNotContains(self.client.get(reverse('po_detail', args=[po.pk])), '1번 결재자')
        self.post('po_submit', po.pk, ok='결재를 올렸습니다', approver=self.u['park'].pk)       # 몰래 보낸 결재자는 무시
        self.assertEqual(ApprovalDoc.objects.latest('id').lines.get().approver, self.u['lee'])

    def test_rules_and_delegation(self):
        self.go('seo')
        data = dict(kind='PO', name='발주 전부', min_amount=0, who1='TEAM_HEAD', who2='', who3='')
        self.post('rule_new', bad='맞지 않습니다', **(data | {'who2': 'USER'}))
        self.post('rule_new', ok='발주 전부', **data)
        self.post('rule_new', bad='겹칩니다', **data)
        self.post('rule_stop', ApprovalRule.objects.get(kind='PO').pk, ok='중지했습니다')
        # 부서장 lee 가 오늘 han 에게 위임 → han 이 kim 의 휴가를 대신 결재
        day = timezone.localdate().isoformat()
        self.go('lee')
        self.post('delegation_new', bad='자기 자신', delegate=self.u['lee'].pk, start=day, end=day)
        self.post('delegation_new', ok='→', delegate=self.u['han'].pk, start=day, end=day)
        self.post('delegation_new', bad='기간이 겹칩니다', delegate=self.u['han'].pk, start=day, end=day)
        self.go('kim')
        self.post('overtime_new', ok='결재를 올렸습니다', day='2026-03-03', start='2026-03-03T18:00', end='2026-03-03T20:00', reason='재고 정리')
        doc = self.approve('han')
        self.assertEqual(doc.lines.get().acted_by, self.u['han'])
        self.go('park')
        self.assertEqual(self.client.get(reverse('approval_detail', args=[doc.pk])).status_code, 404)

    def test_replace_retired_approver(self):
        self.go('kim')
        self.post('overtime_new', day='2026-03-03', start='2026-03-03T18:00', end='2026-03-03T20:00', reason='재고 정리')
        self.go('seo')
        self.post('employee_retire', self.emp['lee'].pk, ok='멈춘 결재가 1건', day='2026-12-01')
        self.assertContains(self.client.get(reverse('approver_change')), '사용 중지됨')
        line = ApprovalDoc.objects.get().lines.get()
        self.post('approver_change', ok='결재자를 바꿨습니다', line=line.pk, user=self.u['ceo'].pk)
        self.approve('ceo')

    # ---- 8장 ----

    def test_request_to_order(self):
        self.go('park')
        self.post('request_new', bad='품목이 하나 이상', request_date='2026-03-02', **self.lines())
        self.post('request_new', ok='결재를 올리세요', request_date='2026-03-02', memo='판촉용',
                  **self.lines(dict(item=self.item.pk, qty=100, price=6000)))
        r = PurchaseRequest.objects.get()
        self.go('han')                                                       # 전체 범위라 보이지만, 발주 권한은 없다
        self.assertEqual(self.client.post(reverse('request_convert', args=[r.pk])).status_code, 403)
        self.go('kim')                                                       # 승인 전 남의 부서 요청은 구매 담당에게도 안 보인다
        self.assertEqual(self.client.get(reverse('request_detail', args=[r.pk])).status_code, 404)
        self.go('park')
        self.post('request_submit', r.pk, ok='결재를 올렸습니다')
        self.approve('ceo')                                                  # 부서장이 대표라 한 번만
        self.go('kim')
        l = r.lines.get()
        self.post('request_convert', r.pk, bad='매입처 코드', partner='없음', day='2026-03-03', **{f'qty_{l.pk}': 1, f'price_{l.pk}': 1})
        self.post('request_convert', r.pk, bad='남은 요청 수량', partner='V001', day='2026-03-03', **{f'qty_{l.pk}': 101, f'price_{l.pk}': 1})
        self.post('request_convert', r.pk, ok='발주를 만들었습니다', partner='V001', day='2026-03-03',
                  **{f'qty_{l.pk}': 60, f'price_{l.pk}': 5500})
        self.assertEqual(PurchaseOrder.objects.get().total, 330_000)
        l.refresh_from_db()
        self.assertEqual(l.remaining, 40)

    def test_expense_to_payment(self):
        from accounting.models import Account
        self.go('kim')
        self.post('expense_new', ok='결재를 올리세요', day='2026-03-02', payee=self.v1.pk, title='프린터 수리', amount=80_000,
                  account=Account.objects.get(code='820').pk)
        e = Expense.objects.get()
        self.post('expense_submit', e.pk, ok='결재 중')
        self.approve('lee')
        self.go('kim')
        self.assertEqual(self.client.post(reverse('expense_pay', args=[e.pk])).status_code, 403)
        self.go('choi')
        self.post('expense_pay', e.pk, ok='지급했습니다', day='2026-03-05')
        self.post('expense_pay', e.pk, bad='지급할 수 없습니다', day='2026-03-05')
        self.assertEqual(Payment.objects.count(), 1)

    # ---- 9·10장 ----

    def test_transfer(self):
        w2 = Warehouse.objects.create(code='W2', name='제2 창고')
        seed_stock(self.item, self.wh, 10, 1000, self.u['admin'])
        self.go('han')
        head = dict(from_wh=self.wh.pk, to_wh=w2.pk, day='2026-12-01')
        self.post('transfer_new', bad='부족', **head, **self.lines(dict(item=self.item.pk, qty=11)))
        self.post('transfer_new', ok='제2 창고', **head, **self.lines(dict(item=self.item.pk, qty=4)))
        self.assertEqual(StockTransfer.objects.get().lines.get().amount, 4000)

    def test_unallocate_and_refund(self):
        c = Partner.objects.get(code='C001')
        v = fs.make_voucher('SALES', c, dt.date(2026, 3, 2), 'SHIPMENT', 1, 100_000, self.u['admin'])
        p = fs.record_payment('IN', c, dt.date(2026, 3, 3), 150_000, self.u['admin'])
        fs.allocate(p.pk, v.pk, 110_000, self.u['admin'])
        self.go('choi')
        self.assertContains(self.client.get(reverse('payment_detail', args=[p.pk])), '남은 금액 40,000원')
        self.post('payment_refund', p.pk, bad='넘습니다', amount=50_000, day='2026-03-04')
        self.post('payment_refund', p.pk, ok='환급을 기록했습니다', amount=40_000, day='2026-03-04')
        a = PaymentAllocation.objects.get()
        self.post('alloc_undo', a.pk, ok='배분을 취소했습니다', day='2026-03-05')
        self.post('alloc_undo', a.pk, bad='이미 취소한', day='2026-03-05')
        self.assertNotContains(self.client.get(reverse('payment_detail', args=[p.pk])), '맞춤 취소')

    # ---- 11~13장 ----

    def test_books(self):
        from accounting.models import Account
        acct = lambda c: Account.objects.get(code=c).pk
        self.go('choi')
        self.post('books_open', ok='장부를 시작했습니다', start='2026-03-01', cash=1_000_000, capital=1_000_000)
        good = self.lines(dict(account=acct('831'), debit=5_000), dict(account=acct('103'), credit=5_000), extra=6)
        self.post('journal_new', bad='장부 시작일', day='2026-02-28', memo='이체 수수료', **good)
        self.post('journal_new', bad='다릅니다', day='2026-03-31', memo='이체 수수료', **(good | {'form-1-credit': 4_000}))
        self.post('journal_new', bad='거래처가 있어야', day='2026-03-31', memo='x', **(good | {'form-0-account': acct('108')}))
        self.post('journal_new', ok='저장했습니다', day='2026-03-31', memo='이체 수수료', **good)
        e = JournalEntry.objects.get(source_type='MANUAL')
        self.post('journal_post', e.pk, ok='확정했습니다')
        r = self.client.get(reverse('trial_balance') + '?m=2026-03')
        self.assertContains(r, '995,000')
        self.assertContains(self.client.get(reverse('income') + '?m=2026-03'), '-5,000')
        self.assertContains(self.client.get(reverse('position') + '?m=2026-03'), '995,000')
        self.assertContains(self.client.get(reverse('reconcile')), '모두 맞습니다')
        self.post('journal_reverse', e.pk, ok='역분개를 만들었습니다', day='2026-04-01')
        opening = JournalEntry.objects.get(source_type='OPENING')
        self.post('journal_reverse', opening.pk, bad='원래 문서에서', day='2026-04-01')

    def test_posting_needs_change_permission(self):
        from django.contrib.auth.models import Permission
        from accounting.models import Account
        writer = User.objects.create_user('writer', password=PW)
        writer.user_permissions.add(*Permission.objects.filter(codename__in=['add_journalentry', 'view_journalentry']))
        self.client.force_login(writer)
        acct = lambda c: Account.objects.get(code=c).pk
        two = self.lines(dict(account=acct('831'), debit=5_000), dict(account=acct('103'), credit=5_000), extra=6)
        self.post('journal_new', bad='확정할 권한이 없습니다', day='2026-03-31', memo='x', post='on', **two)
        self.post('journal_new', ok='저장했습니다', day='2026-03-31', memo='x', **two)

    def test_attach_only_while_in_progress(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        po = ps.create_order(self.v1, dt.date(2026, 3, 2), [(self.item, 10, 500)], self.u['kim'])
        doc = ap.submit(po.pk, [self.u['lee']], self.u['kim'])
        doc.ccs.create(user=self.u['park'])
        send = lambda: self.client.post(reverse('attach_upload', args=[doc.pk]), {'file': SimpleUploadedFile('a.txt', b'a')})
        self.go('park')                                                  # 참조자는 보기만
        self.assertContains(self.client.get(reverse('approval_inbox')), '참조된 결재')
        self.assertNotContains(self.client.get(reverse('approval_detail', args=[doc.pk])), 'name="file"')
        self.assertEqual(send().status_code, 403)
        self.go('lee')
        self.post('approval_act', doc.pk, 'approve', ok='승인했습니다')
        self.assertEqual(send().status_code, 403)                        # 끝난 결재에는 더하지 않는다

    def test_reopen_needs_permission(self):
        self.go('choi')
        self.post('close_list', ok='마감했습니다', yyyymm='2026-03', kind='TRADE')
        self.post('close_list', bad='권한이 없습니다', yyyymm='202603', reopen='TRADE', reason='전표 누락')
        self.go('ceo')
        self.post('close_list', bad='이유를 적어', yyyymm='202603', reopen='TRADE', reason='')
        self.post('close_list', ok='마감을 풀었습니다', yyyymm='202603', reopen='TRADE', reason='전표 누락')
        self.assertFalse(PeriodClose.objects.exists())

    # ---- 14·15장 ----

    def punches(self, e, ym):
        y, m = int(ym[:4]), int(ym[4:])
        for d in hs.workdays(e, dt.date(y, m, 1), dt.date(y, m + 1, 1) - dt.timedelta(1)):
            for h, k in ((9, 'IN'), (18, 'OUT')):
                at.punch(e, timezone.make_aware(dt.datetime.combine(d, dt.time(h))), k)

    def test_attendance_and_leave(self):
        kim = self.emp['kim']
        self.punches(kim, '202603')
        self.go('seo')
        self.post('attendance_compute', bad='아직 끝나지 않은 달', m=timezone.localdate().strftime('%Y-%m'))
        self.post('attendance_compute', ok='근태를 계산했습니다', m='2026-03')
        self.post('punch_new', ok='넣었습니다', employee=kim.pk, at='2026-03-07T10:00', kind='IN', reason='카드 놓고 옴')
        day = timezone.localdate()
        LeaveGrant.objects.create(employee=kim, kind='ANNUAL', grant_date=day - dt.timedelta(400), expire_date=day + dt.timedelta(30), days=2)
        self.go('kim')
        self.assertContains(self.client.get(reverse('attendance_person', args=[kim.pk]) + '?m=2026-03'), '2026-03-02')
        self.assertEqual(self.client.get(reverse('attendance_person', args=[self.emp['lee'].pk])).status_code, 404)
        self.post('leave_new', bad='앞입니다', start='2026-03-10', end='2026-03-09', unit='DAY')
        self.post('leave_new', ok='결재를 올렸습니다', start='2026-03-10', end='2026-03-10', unit='DAY')
        r = LeaveRequest.objects.get()
        self.assertContains(self.client.get(reverse('leave_list')), '2.0일')
        self.go('park')
        self.assertEqual(self.client.get(reverse('leave_detail', args=[r.pk])).status_code, 404)
        self.approve('lee')
        self.assertEqual(DailyAttendance.objects.get(employee=kim, work_date='2026-03-10').leave, 480)
        self.go('kim')
        self.assertEqual(self.client.post(reverse('leave_cancel', args=[r.pk])).status_code, 403)
        self.go('seo')
        self.assertContains(self.client.get(reverse('leave_balance')), '1.0')
        self.post('leave_cancel', r.pk, ok='연차를 되돌렸습니다')
        self.post('leave_grant', ok='근태가 계산되지 않았습니다', day=day.isoformat())

    # ---- 16·17장 ----

    def test_payroll(self):
        from .test_v2_payroll_confirm import JAN
        test_rates()
        Employee.objects.exclude(pk=self.emp['kim'].pk).update(retire_date=dt.date(2026, 12, 31))
        kim = self.emp['kim']
        self.punches(kim, '202703')
        at.compute_month(kim, '202703')
        test_profile(kim, JAN)
        self.go('seo')
        base = self.client.get(reverse('pay_set')).context['form'].fields['item'].queryset.get(code='BASE')
        self.post('pay_set', ok='2,090,000', employee=kim.pk, item=base.pk, amount=2_090_000, start='2027-01-04')
        run = dict(yyyymm='2027-03', pay_date='2027-04-10')
        self.post('payroll_new', bad='근태 마감을 먼저', **run)
        fs.close_period('202703', self.u['admin'], kind='ATTEND')
        self.post('payroll_new', ok='계산했습니다', **run)
        r = PayrollRun.objects.get()
        self.assertContains(self.client.get(reverse('payroll_person', args=[r.pk, kim.pk])), '계산 근거')
        self.post('pay_adjust', ok='격려금', employee=kim.pk, yyyymm='2027-03', mode='ADD', amount=100_000, reason='격려금',
                  item=self.client.get(reverse('pay_adjust')).context['form'].fields['item'].queryset.get(code='EXTRA').pk)
        seen = lambda: cf.stamp(r)
        old = seen()
        self.post('payroll_act', r.pk, 'confirm', bad='다시 계산하고', seen=old)
        self.post('payroll_act', r.pk, 'recompute', ok='다시 계산했습니다')
        self.post('payroll_act', r.pk, 'confirm', bad='화면을 연 뒤에', seen=old)        # 다른 사람이 다시 계산한 뒤의 옛 화면
        self.assertContains(self.client.get(reverse('payroll_detail', args=[r.pk])), f'value="{seen()}"')
        self.post('payroll_act', r.pk, 'confirm', ok='확정하고', seen=seen())
        page = self.client.get(reverse('payroll_detail', args=[r.pk]))
        left = page.context['actions'][0]['fields'][1]
        self.assertEqual(left[0], f'amt_{kim.pk}')
        self.post('payroll_act', r.pk, 'payout', bad='맞지 않습니다', day='2027-04-10', **{left[0]: left[3] + 1})
        self.post('payroll_act', r.pk, 'payout', ok='기록했습니다', day='2027-04-10', **{left[0]: left[3]})
        self.post('payroll_act', r.pk, 'correct', bad='차이가 없습니다', day='2027-05-10', reason='확인')
        self.post('pay_adjust', employee=kim.pk, yyyymm='2027-03', mode='ADD', amount=150_000, reason='격려금 정정',
                  item=self.client.get(reverse('pay_adjust')).context['form'].fields['item'].queryset.get(code='EXTRA').pk)
        self.post('payroll_act', r.pk, 'correct', ok='정정 급여를 만들었습니다', day='2027-05-10', reason='격려금 정정')
        c = PayrollRun.objects.get(kind='CORRECTION')
        self.post('payroll_act', c.pk, 'drop')
        self.assertFalse(PayrollRun.objects.filter(kind='CORRECTION').exists())
        for who in ('lee', 'ceo', 'choi'):                                  # 부서장·대표·재무에게도 급여는 보이지 않는다
            self.go(who)
            self.assertEqual(self.client.get(reverse('payroll_detail', args=[r.pk])).status_code, 403)

    # ---- 18장 ----

    def test_bom_and_assembly(self):
        self.go('han')
        gift = Item.objects.create(code='G001', name='선물 세트', category=self.item.category, unit_code='EA', stock_type='PRODUCT')
        note = Item.objects.get(code='N001')
        self.post('bom_new', ok='볼펜 검정 2', product=gift.pk,
                  **self.lines(dict(item=self.item.pk, qty=2), dict(item=note.pk, qty=1)))
        self.post('assembly_new', ok='모자람', product=gift.pk, qty=3, warehouse=self.wh.pk, day='2026-12-01')
        o = AssemblyOrder.objects.get()
        self.post('assembly_act', o.pk, 'complete', bad='볼펜 검정 6개')
        seed_stock(self.item, self.wh, 10, 1000, self.u['admin'])
        seed_stock(note, self.wh, 10, 2000, self.u['admin'])
        self.post('assembly_act', o.pk, 'complete', ok='12,000')
        self.post('assembly_act', o.pk, 'cancel', bad='취소할 수 없습니다')
