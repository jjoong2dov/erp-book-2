"""2권 16장: 급여 항목과 계산 구조.

값이 바뀌는 것(가산율, 보험 요율, 월 소정 근로시간 등)은 코드에 박지 않고 '기간 있는 규칙 표'(PayRule)에 둔다.
1권 9장의 거래처별 단가처럼 [시작일, 끝날 다음 날) 기간을 두고, 같은 규칙의 기간은 겹칠 수 없다.
규칙 한 줄마다 출처와 확인한 날을 적는다(부록 D).
"""
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import BigIntegerRangeField, DateRangeField, RangeOperators
from django.db import models
from django.db.models import Q

from common.models import Stamped
from hr.models import Employee


class PayItem(models.Model):
    EARN, DEDUCT, FIRM = 'EARN', 'DEDUCT', 'FIRM'      # FIRM: 사업주 부담(17장, 명세서의 공제가 아니다)
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=50)
    kind = models.CharField(max_length=6, choices=[(EARN, '지급'), (DEDUCT, '공제'), (FIRM, '사업주 부담')])
    taxable = models.BooleanField(default=True)       # 소득세 과세 대상인가(비과세 식대 등은 False)
    ordinary = models.BooleanField(default=False)     # 통상임금에 넣는가(예제 회사 기준, 16장 상자)
    sort = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(kind__in=['EARN', 'DEDUCT', 'FIRM']), name='ck_pay_item_kind'),
                       models.CheckConstraint(condition=Q(kind='EARN') | Q(taxable=False, ordinary=False),
                                              name='ck_pay_item_deduct_flags')]
        ordering = ['sort', 'code']


class PayRule(models.Model):
    """기간 있는 규칙 값. key 예: OT_RATE(연장 가산율 0.5), MONTHLY_HOURS(209), NPS_EMP_RATE …"""
    key = models.CharField(max_length=30)
    value = models.DecimalField(max_digits=14, decimal_places=6)
    period = DateRangeField()
    source = models.CharField(max_length=200)          # 근거(법 조문·고시·회사 규정)
    checked_on = models.DateField()                    # 확인한 날

    class Meta:
        constraints = [ExclusionConstraint(name='ex_pay_rule_period', expressions=[
            ('key', RangeOperators.EQUAL), ('period', RangeOperators.OVERLAPS)])]


class EmployeePay(models.Model):
    """직원별 고정 지급 항목(기본급·직책 수당·식대 등)과 적용 기간."""
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='pays')
    item = models.ForeignKey(PayItem, on_delete=models.PROTECT)
    amount = models.BigIntegerField()
    period = DateRangeField()

    class Meta:
        constraints = [
            ExclusionConstraint(name='ex_employee_pay_period', expressions=[
                ('employee', RangeOperators.EQUAL), ('item', RangeOperators.EQUAL), ('period', RangeOperators.OVERLAPS)]),
            models.CheckConstraint(condition=Q(amount__gte=0), name='ck_employee_pay_amount'),
        ]


class PayrollRun(Stamped):
    """한 달 급여 계산 한 번. 확정(CONFIRMED)하면 고치지 않고, 잘못은 정정 급여(CORRECTION)로."""
    DRAFT, CONFIRMED = 'DRAFT', 'CONFIRMED'
    REGULAR, CORRECTION = 'REGULAR', 'CORRECTION'
    yyyymm = models.CharField(max_length=6)
    kind = models.CharField(max_length=10, choices=[(REGULAR, '정기'), (CORRECTION, '정정')], default=REGULAR)
    corrects = models.ForeignKey('self', on_delete=models.PROTECT, null=True, blank=True, related_name='corrections')
    pay_date = models.DateField()
    status = models.CharField(max_length=10, choices=[(DRAFT, '계산 중'), (CONFIRMED, '확정')], default=DRAFT,
                              db_default=DRAFT)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['yyyymm'], condition=Q(kind='REGULAR'), name='uq_payroll_regular'),
            models.CheckConstraint(condition=Q(kind='REGULAR', corrects__isnull=True) |
                                   Q(kind='CORRECTION', corrects__isnull=False), name='ck_payroll_correction'),
        ]


class PayLine(models.Model):
    """급여 한 줄: 누구에게 어떤 항목을 얼마. basis 에 계산 근거를 사람이 읽을 수 있게 남긴다."""
    run = models.ForeignKey(PayrollRun, on_delete=models.CASCADE, related_name='lines')
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='+')
    item = models.ForeignKey(PayItem, on_delete=models.PROTECT)
    amount = models.BigIntegerField()
    basis = models.CharField(max_length=300)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['run', 'employee', 'item'], name='uq_pay_line')]


# ---- 2권 17장: 공제·확정·명세서 ----

class PayProfile(models.Model):
    """직원별 공제 기준과 적용 기간. 보험 기준액은 공단이 정해 알려 준 값을 적는다(급여에서 계산하지 않는다).
    주민등록번호는 저장하지 않는다."""
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='pay_profiles')
    period = DateRangeField()
    nps_base = models.BigIntegerField()                          # 국민연금 기준소득월액(0 이면 대상 아님)
    health_base = models.BigIntegerField()                       # 건강보험 보수월액(0 이면 대상 아님)
    emp_insured = models.BooleanField(default=True)              # 고용보험 실업급여 대상
    family = models.PositiveSmallIntegerField(default=1)         # 공제 대상 가족 수(본인 포함)
    children = models.PositiveSmallIntegerField(default=0)       # 그중 8~20세 자녀 수
    tax_percent = models.PositiveSmallIntegerField(default=100)  # 원천징수 비율 80/100/120

    class Meta:
        constraints = [
            ExclusionConstraint(name='ex_pay_profile_period', expressions=[
                ('employee', RangeOperators.EQUAL), ('period', RangeOperators.OVERLAPS)]),
            models.CheckConstraint(condition=Q(tax_percent__in=[80, 100, 120]), name='ck_profile_tax_percent'),
            models.CheckConstraint(condition=Q(family__gte=1), name='ck_profile_family'),
            models.CheckConstraint(condition=Q(nps_base__gte=0, health_base__gte=0), name='ck_profile_bases'),
        ]


class TaxBracket(models.Model):
    """근로소득 간이세액표 한 칸: 월급여 [이상, 미만) × 공제 대상 가족 수 → 세액."""
    period = DateRangeField()
    wage = BigIntegerRangeField()
    family = models.PositiveSmallIntegerField()
    tax = models.BigIntegerField()
    source = models.CharField(max_length=200)

    class Meta:
        constraints = [
            ExclusionConstraint(name='ex_tax_bracket', index_type='gist', expressions=[
                ('family', RangeOperators.EQUAL), ('wage', RangeOperators.OVERLAPS),
                ('period', RangeOperators.OVERLAPS)]),
            models.CheckConstraint(condition=Q(tax__gte=0), name='ck_tax_bracket_tax'),
        ]


class PayAdjustment(Stamped):
    """사람이 넣는 조정. SET: 계산값 대신 이 금액(공단 고지액), ADD: 더하기(연말정산 환급은 음수)."""
    SET, ADD = 'SET', 'ADD'
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='+')
    yyyymm = models.CharField(max_length=6)
    item = models.ForeignKey(PayItem, on_delete=models.PROTECT)
    mode = models.CharField(max_length=3, choices=[(SET, '대신'), (ADD, '더하기')])
    amount = models.BigIntegerField()
    reason = models.CharField(max_length=100)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['employee', 'yyyymm', 'item', 'mode'], name='uq_pay_adjustment'),
            models.CheckConstraint(condition=Q(mode__in=['SET', 'ADD']) & ~Q(reason=''), name='ck_pay_adjustment'),
        ]


class Payout(models.Model):
    """은행 이체 결과 한 건. 보낸 돈은 양수, 정정으로 줄어 돌려받은 돈은 음수. 급여대장의 차인 지급액과 대조한다."""
    run = models.ForeignKey(PayrollRun, on_delete=models.PROTECT, related_name='payouts')
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='+')
    amount = models.BigIntegerField()
    paid_date = models.DateField()

    class Meta:
        constraints = [models.CheckConstraint(condition=~Q(amount=0), name='ck_payout_amount')]


class Payslip(models.Model):
    """임금명세서 교부 기록. 금액은 확정된 급여 줄에서 그때그때 만들고(확정 뒤에는 바뀌지 않으므로),
    나중에 바뀔 수 있는 근로 시간만 확정할 때 적어 둔다."""
    run = models.ForeignKey(PayrollRun, on_delete=models.PROTECT, related_name='payslips')
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='payslips')
    hours = models.JSONField(default=list)                 # [['연장', 2.0], …]
    issued_at = models.DateTimeField(auto_now_add=True)
    first_viewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['run', 'employee'], name='uq_payslip')]
