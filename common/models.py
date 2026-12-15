from django.conf import settings
from django.db import models


class Stamped(models.Model):
    """모든 업무 테이블의 공통 필드: 누가·언제 만들고 고쳤나."""
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   null=True, blank=True, related_name='+')
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   null=True, blank=True, related_name='+')

    class Meta:
        abstract = True


class DeptStamped(models.Model):
    """2권 4장: 문서를 만든 당시의 부서. 작성자가 나중에 부서를 옮겨도 문서는 그대로 남는다."""
    dept = models.ForeignKey('accounts.Department', on_delete=models.PROTECT, null=True, blank=True,
                             related_name='+')
    dept_name = models.CharField(max_length=100, blank=True)  # 만든 당시 부서 이름

    class Meta:
        abstract = True


class CommonCodeGroup(models.Model):
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class CommonCode(models.Model):
    group = models.ForeignKey(CommonCodeGroup, on_delete=models.PROTECT, related_name='codes')
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=100)
    sort = models.PositiveSmallIntegerField(default=0, db_default=0)
    is_active = models.BooleanField(default=True, db_default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['group', 'code'], name='uq_common_code')]
        ordering = ['group', 'sort', 'code']

    def __str__(self):
        return self.name


class DocSequence(models.Model):
    """문서 번호 발급기. (종류, 연도)마다 한 줄, 행 잠금으로 겹치지 않게 발급한다."""
    doc_type = models.CharField(max_length=10)
    year = models.PositiveSmallIntegerField()
    last_no = models.PositiveIntegerField(default=0, db_default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['doc_type', 'year'], name='uq_doc_sequence')]


class RequestKey(models.Model):
    """같은 요청이 두 번 들어와도 한 번만 처리하기 위한 열쇠."""
    key = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)


class AuditLog(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                              null=True, related_name='+')
    action = models.CharField(max_length=30)
    table = models.CharField(max_length=60)
    row_id = models.BigIntegerField()
    before = models.JSONField(null=True)
    after = models.JSONField(null=True)
    at = models.DateTimeField(auto_now_add=True)
    ip = models.GenericIPAddressField(null=True)

    class Meta:
        indexes = [models.Index(fields=['table', 'row_id'], name='ix_audit_row'),
                   models.Index(fields=['at'], name='ix_audit_at')]
