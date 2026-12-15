"""2권 16장: 급여 항목과 계산 구조.

값이 바뀌는 것(가산율, 보험 요율, 월 소정 근로시간 등)은 코드에 박지 않고 '기간 있는 규칙 표'(PayRule)에 둔다.
1권 9장의 거래처별 단가처럼 [시작일, 끝날 다음 날) 기간을 두고, 같은 규칙의 기간은 겹칠 수 없다.
규칙 한 줄마다 출처와 확인한 날을 적는다(부록 D).
"""
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateRangeField, RangeOperators
from django.db import models
from django.db.models import F, Q

from common.models import Stamped
from hr.models import Employee


class PayItem(models.Model):
    EARN, DEDUCT = 'EARN', 'DEDUCT'
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=50)
    kind = models.CharField(max_length=6, choices=[(EARN, '지급'), (DEDUCT, '공제')])
    taxable = models.BooleanField(default=True)       # 소득세 과세 대상인가(비과세 식대 등은 False)
    ordinary = models.BooleanField(default=False)     # 통상임금에 넣는가(예제 회사 기준, 16장 상자)
    sort = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(kind__in=['EARN', 'DEDUCT']), name='ck_pay_item_kind'),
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
