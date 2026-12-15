"""예제상사 초기 데이터: 역할(권한 그룹)·부서·사용자·코드·창고·거래처·품목.
python manage.py seed_demo  (여러 번 실행해도 같은 결과)"""
from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import DataScope, Department, User
from common.models import CommonCode, CommonCodeGroup
from masters.models import Item, ItemCategory, Partner, Warehouse

ROLES = {
    '구매': ['masters.view_partner', 'masters.view_item', 'purchase.view_purchaseorder',
             'purchase.add_purchaseorder', 'purchase.change_purchaseorder',
             'inventory.view_stockbalance', 'inventory.view_stockledger'],
    '창고': ['inventory.view_returndoc', 'inventory.add_returndoc', 'inventory.add_stockadjustment',
             'inventory.view_stockcount', 'inventory.add_stockcount', 'inventory.change_stockcount',
             'purchase.view_purchaseorder', 'purchase.add_receipt', 'purchase.change_receipt',
             'sales.view_salesorder', 'sales.add_shipment', 'sales.change_shipment',
             'inventory.view_stockbalance', 'inventory.view_stockledger'],
    '영업': ['masters.view_partner', 'masters.view_item', 'sales.view_salesorder',
             'sales.add_salesorder', 'sales.change_salesorder', 'inventory.view_stockbalance'],
    '재무': ['masters.view_partner', 'finance.view_tradevoucher', 'finance.add_payment',
             'finance.add_paymentallocation', 'finance.add_periodclose'],
    '기준정보': ['masters.view_partner', 'masters.change_partner', 'masters.add_partner',
                 'masters.view_item', 'masters.change_item', 'masters.add_item',
                 'masters.view_partnerprice', 'masters.add_partnerprice', 'masters.change_partnerprice'],
    # ---- 2권 ----
    '직원': ['purchase.view_purchaserequest', 'purchase.add_purchaserequest', 'finance.view_expense',
             'finance.add_expense'],
    '조립': ['inventory.view_stocktransfer', 'inventory.add_stocktransfer', 'inventory.view_bom',
             'inventory.add_bom', 'inventory.view_assemblyorder', 'inventory.add_assemblyorder',
             'inventory.change_assemblyorder'],
    '회계': ['accounting.view_journalentry', 'accounting.add_journalentry', 'accounting.change_journalentry',
             'accounting.add_booksetup'],
    '인사': ['accounts.view_department', 'accounts.change_department', 'hr.view_employee', 'hr.add_employee',
             'hr.change_employee', 'hr.view_holiday', 'hr.add_holiday', 'hr.view_dailyattendance',
             'hr.change_dailyattendance', 'hr.add_punch', 'hr.view_overtimerequest', 'hr.view_leaverequest',
             'hr.change_leaverequest', 'hr.view_leavegrant', 'hr.add_leavegrant', 'approval.view_approvalrule',
             'approval.add_approvalrule', 'approval.change_approvalrule', 'approval.change_approvalline'],
    '급여': ['payroll.view_payrollrun', 'payroll.add_payrollrun', 'payroll.change_payrollrun',
             'payroll.view_employeepay', 'payroll.add_employeepay', 'payroll.add_payprofile',
             'payroll.view_payadjustment', 'payroll.add_payadjustment', 'payroll.view_payrule',
             'payroll.add_payrule'],
    '마감 풀기': ['finance.view_tradevoucher', 'finance.add_periodclose', 'finance.delete_periodclose'],
}
# (아이디, 성, 이름, 부서, 역할들, 데이터 범위)
USERS = [
    ('kim', '김', '구매', 'BUY', ['구매', '직원'], 'DEPT'),
    ('lee', '이', '팀장', 'BUY', ['구매', '직원'], 'DEPT'),
    ('park', '박', '영업', 'SALES', ['영업', '직원'], 'OWN'),
    ('han', '한', '창고', 'LOGI', ['창고', '조립', '직원'], 'ALL'),
    ('choi', '최', '재무', 'FIN', ['재무', '기준정보', '회계', '직원'], 'ALL'),
    ('seo', '서', '인사', 'HR', ['인사', '급여', '직원'], 'ALL'),        # 2권 5장
    ('ceo', '오', '대표', 'HQ', ['마감 풀기'], 'ALL'),
]
HEADS = {'HQ': 'ceo', 'BUY': 'lee', 'SALES': 'ceo', 'LOGI': 'ceo', 'FIN': 'ceo', 'HR': 'ceo'}     # 부서장(2권 7장)
CODES = {
    'UNIT': [('EA', '개'), ('BOX', '상자'), ('PK', '묶음')],
    'POSITION': [('STAFF', '사원'), ('MGR', '팀장'), ('CEO', '대표')],
    'ADJ_REASON': [('BROKEN', '파손'), ('LOST', '분실'), ('FOUND', '발견'), ('COUNT', '실사 차이')],
    'PAY_METHOD': [('BANK', '계좌 이체'), ('CARD', '카드'), ('CASH', '현금')],
}


class Command(BaseCommand):
    help = '예제상사 초기 데이터'

    def add_arguments(self, p):
        p.add_argument('--password', default='demo-pass-2027')

    @transaction.atomic
    def handle(self, *a, password, **kw):
        for g, codes in CODES.items():
            grp, _ = CommonCodeGroup.objects.get_or_create(code=g, defaults={'name': g})
            for i, (c, n) in enumerate(codes):
                CommonCode.objects.get_or_create(group=grp, code=c, defaults={'name': n, 'sort': i})
        for name, perms in ROLES.items():
            g, _ = Group.objects.get_or_create(name=name)
            g.permissions.add(*[Permission.objects.get(content_type__app_label=p.split('.')[0],
                                                      codename=p.split('.')[1]) for p in perms])
        depts = {c: Department.objects.get_or_create(code=c, defaults={'name': n})[0]
                 for c, n in [('BUY', '구매팀'), ('SALES', '영업팀'), ('LOGI', '물류팀'), ('FIN', '재무팀'),
                              ('HR', '인사팀'), ('HQ', '본사')]}
        if not User.objects.filter(username='admin').exists():
            User.objects.create_superuser('admin', password=password)
        for un, last, first, d, roles, scope in USERS:
            u, created = User.objects.get_or_create(username=un, defaults=dict(
                last_name=last, first_name=first, department=depts[d]))
            if created:
                u.set_password(password)
                u.save()
            u.groups.add(*Group.objects.filter(name__in=roles))         # 빠진 역할만 더한다. 화면에서 바꾼 권한은 지우지 않는다
            DataScope.objects.get_or_create(user=u, defaults={'scope': scope})
        Warehouse.objects.get_or_create(code='W1', defaults={'name': '본사 창고'})
        cats = {c: ItemCategory.objects.get_or_create(code=c, defaults={'name': n})[0]
                for c, n in [('PEN', '필기구'), ('PAPER', '종이류'), ('OFFICE', '사무기기')]}
        for code, name, cat, unit in [('P001', '볼펜 검정', 'PEN', 'EA'), ('P002', '볼펜 빨강', 'PEN', 'EA'),
                                      ('N001', '노트 A5', 'PAPER', 'EA'), ('A401', 'A4 복사지 500매', 'PAPER', 'PK'),
                                      ('S001', '스테이플러', 'OFFICE', 'EA')]:
            Item.objects.get_or_create(code=code, defaults=dict(name=name, category=cats[cat], unit_code=unit))
        for code, name, t in [('V001', '가나문구', 'BUY'), ('V002', '바다제지', 'BUY'),
                              ('C001', '다라상회', 'SELL'), ('C002', '마루오피스', 'SELL'), ('C003', '사슴상사', 'BOTH')]:
            Partner.objects.get_or_create(code=code, defaults=dict(name=name, type=t))
        self.book2(depts)
        if kw.get('verbosity', 1):
            self.stdout.write(self.style.SUCCESS('예제 데이터를 넣었습니다.'))

    def book2(self, depts):
        """2권: 부서 트리·부서장, 결재선 규칙, 직원. 이미 있으면 건드리지 않는다."""
        import datetime as dt

        from approval.models import ApprovalRule
        from approval.services import add_rule
        from hr.models import Employee, WorkSchedule
        from hr.services import hire
        users = {u.username: u for u in User.objects.all()}
        for code, d in depts.items():
            if d.head_id is None:
                d.head = users[HEADS[code]]
                d.parent = d.parent or (None if code == 'HQ' else depts['HQ'])     # 옮겨 둔 부서는 그대로
                d.save(update_fields=['head', 'parent'])
        have = set(ApprovalRule.objects.values_list('kind', flat=True))
        for kind in {'PR', 'EX'} - have:
            add_rule(kind, 0, 500_000, '50만 원 미만: 부서장', [('TEAM_HEAD', None)])
            add_rule(kind, 500_000, None, '50만 원 이상: 부서장과 대표', [('TEAM_HEAD', None), ('USER', users['ceo'])])
        for kind in {'OT', 'LV'} - have:                # 초과 근무(14장), 휴가(15장)
            add_rule(kind, 0, None, '부서장', [('TEAM_HEAD', None)])
        sch, _ = WorkSchedule.objects.get_or_create(code='NORMAL', defaults=dict(
            name='통상 근무', start_time=dt.time(9), end_time=dt.time(18), break_minutes=60))
        if not Employee.objects.exists():
            for n, un in enumerate(['lee', 'kim', 'park', 'han', 'choi', 'seo'], 1):
                u = users[un]
                hire(f'E{n:03}', f'{u.last_name}{u.first_name}', u.department, dt.date(2026, 1, 5), sch, users['admin'], user=u)
