from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateRangeField, RangeOperators
from django.db import models
from django.db.models import F, Func, Q
from django.db.models.lookups import Exact

from common.models import Stamped


class ApprovalDoc(Stamped):
    """결재 문서. 반려 뒤 다시 올리면 새 결재 문서가 생긴다. 종류는 approval/kinds.py 에 등록."""
    IN_PROGRESS, APPROVED, REJECTED, RECALLED = 'IN_PROGRESS', 'APPROVED', 'REJECTED', 'RECALLED'
    STATUSES = [(IN_PROGRESS, '진행 중'), (APPROVED, '승인'), (REJECTED, '반려'), (RECALLED, '회수')]
    # 2권 6장: 결재 대상 종류. 대상 문서마다 FK 칸을 하나씩 두고(대상이 지워지지 않게 PROTECT),
    # 종류에 맞는 칸 하나만 채워졌는지 CHECK 로 지킨다. "종류 + 아무 id" 한 칸으로 두면 DB 가 대상을 보장하지 못한다.
    kind = models.CharField(max_length=10, default='PO', db_default='PO')
    order = models.ForeignKey('purchase.PurchaseOrder', on_delete=models.PROTECT, null=True, blank=True,
                              related_name='approvals')
    request = models.ForeignKey('purchase.PurchaseRequest', on_delete=models.PROTECT, null=True, blank=True,
                                related_name='approvals')
    expense = models.ForeignKey('finance.Expense', on_delete=models.PROTECT, null=True, blank=True,
                                related_name='approvals')
    overtime = models.ForeignKey('hr.OvertimeRequest', on_delete=models.PROTECT, null=True, blank=True,
                                 related_name='approvals')
    leave = models.ForeignKey('hr.LeaveRequest', on_delete=models.PROTECT, null=True, blank=True,
                              related_name='approvals')
    title = models.CharField(max_length=200)
    drafter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                related_name='drafted_approvals')
    status = models.CharField(max_length=12, choices=STATUSES, default=IN_PROGRESS, db_default=IN_PROGRESS)
    current_step = models.PositiveSmallIntegerField(default=1)

    class Meta:
        constraints = [
            # 한 발주에 진행 중인 결재는 하나뿐
            models.UniqueConstraint(fields=['order'], condition=Q(status='IN_PROGRESS'),
                                    name='uq_one_open_approval_per_po'),
            models.CheckConstraint(condition=Q(status__in=['IN_PROGRESS', 'APPROVED',
                                                           'REJECTED', 'RECALLED']),
                                   name='ck_approval_status'),
            # 종류에 맞는 칸 하나만 채운다(나머지는 비어야 한다)
            # (14장부터는 칸이 넷이라, 채워진 칸 수를 세는 식으로 쓴다)
            models.CheckConstraint(condition=(Q(kind='PO', order__isnull=False) | Q(kind='PR', request__isnull=False) |
                                              Q(kind='EX', expense__isnull=False) | Q(kind='OT', overtime__isnull=False) |
                                              Q(kind='LV', leave__isnull=False)),
                                   name='ck_approval_target'),
            models.CheckConstraint(condition=Exact(Func(F('order'), F('request'), F('expense'), F('overtime'), F('leave'),
                                                        function='num_nonnulls', output_field=models.IntegerField()), 1),
                                   name='ck_approval_one_target'),
            models.UniqueConstraint(fields=['request'], condition=Q(status='IN_PROGRESS'),
                                    name='uq_one_open_approval_per_pr'),
            models.UniqueConstraint(fields=['expense'], condition=Q(status='IN_PROGRESS'),
                                    name='uq_one_open_approval_per_ex'),
            models.UniqueConstraint(fields=['overtime'], condition=Q(status='IN_PROGRESS'),
                                    name='uq_one_open_approval_per_ot'),
            models.UniqueConstraint(fields=['leave'], condition=Q(status='IN_PROGRESS'),
                                    name='uq_one_open_approval_per_lv'),
        ]


class ApprovalLine(models.Model):
    WAITING, APPROVED, REJECTED = 'WAITING', 'APPROVED', 'REJECTED'
    doc = models.ForeignKey(ApprovalDoc, on_delete=models.CASCADE, related_name='lines')
    step = models.PositiveSmallIntegerField()
    approver = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                 related_name='approval_lines')
    status = models.CharField(max_length=8, default=WAITING, db_default=WAITING)
    acted_at = models.DateTimeField(null=True, blank=True)
    # 2권 7장: 실제로 처리한 사람. 대결이면 approver 와 다르다.
    acted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                 related_name='+')
    comment = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['doc', 'step'], name='uq_approval_step')]
        ordering = ['doc', 'step']


class ApprovalHistory(models.Model):
    doc = models.ForeignKey(ApprovalDoc, on_delete=models.CASCADE, related_name='history')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    action = models.CharField(max_length=10)  # SUBMIT APPROVE REJECT RECALL
    comment = models.CharField(max_length=200, blank=True)
    at = models.DateTimeField(auto_now_add=True)


class Attachment(models.Model):
    doc = models.ForeignKey(ApprovalDoc, on_delete=models.PROTECT, related_name='attachments')
    file = models.FileField(upload_to='attach/%Y/%m/')
    original_name = models.CharField(max_length=200)
    size = models.BigIntegerField()
    uploader = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    uploaded_at = models.DateTimeField(auto_now_add=True)


class ApprovalRule(models.Model):
    """2권 7장: 결재선 규칙. 문서 종류와 금액 구간마다 결재 단계를 정한다.
    금액 구간 [min_amount, max_amount) — max 가 비면 끝없음. 같은 종류에서 구간이 겹치면 안 된다(아래 서비스에서 검사)."""
    kind = models.CharField(max_length=10)
    min_amount = models.BigIntegerField(default=0)
    max_amount = models.BigIntegerField(null=True, blank=True)
    name = models.CharField(max_length=50)          # '50만 원 미만 팀장 전결'
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(max_amount__isnull=True) | Q(max_amount__gt=F('min_amount')),
                                              name='ck_rule_amount')]


class ApprovalRuleStep(models.Model):
    TEAM_HEAD, UPPER_HEAD, USER = 'TEAM_HEAD', 'UPPER_HEAD', 'USER'
    rule = models.ForeignKey(ApprovalRule, on_delete=models.CASCADE, related_name='steps')
    step = models.PositiveSmallIntegerField()
    who = models.CharField(max_length=10, choices=[(TEAM_HEAD, '작성자 부서장'), (UPPER_HEAD, '위 부서장'),
                                                  (USER, '지정한 사람')])
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                             related_name='+')

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['rule', 'step'], name='uq_rule_step'),
            models.CheckConstraint(condition=Q(who='USER', user__isnull=False) |
                                   Q(who__in=['TEAM_HEAD', 'UPPER_HEAD'], user__isnull=True), name='ck_rule_step_who'),
        ]
        ordering = ['rule', 'step']


class Delegation(models.Model):
    """대결: 부재 기간 동안 내 결재를 다른 사람이 대신. 한 사람의 위임 기간은 겹칠 수 없다."""
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='delegations')
    delegate = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    period = DateRangeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            ExclusionConstraint(name='ex_delegation_period', expressions=[('owner', RangeOperators.EQUAL),
                                                                          ('period', RangeOperators.OVERLAPS)]),
            models.CheckConstraint(condition=~Q(owner=F('delegate')), name='ck_delegation_not_self'),
        ]


class ApprovalCC(models.Model):
    """참조: 결재는 하지 않고 볼 수만 있는 사람."""
    doc = models.ForeignKey(ApprovalDoc, on_delete=models.CASCADE, related_name='ccs')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['doc', 'user'], name='uq_approval_cc')]
