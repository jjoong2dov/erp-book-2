"""2권 11장: 복식부기.

거래 하나를 차변(왼쪽)과 대변(오른쪽)에 같은 금액으로 적는다. 분개 전표(JournalEntry) 하나에 줄(JournalLine)이
여럿 있고, 확정(POSTED)한 전표는 차변 합계 = 대변 합계여야 한다. 이 규칙은 여러 줄에 걸쳐 있어 CHECK 로는
못 지키므로, 트랜잭션이 끝날 때 검사하는 지연 제약 트리거(migrations/0002)로 DB 가 지킨다.
"""
from django.db import models
from django.db.models import F, Q

from common.models import Stamped


class Account(models.Model):
    """계정과목. 이 책은 작은 유통·조립 회사에 필요한 만큼만(부록 C)."""
    ASSET, LIABILITY, EQUITY, REVENUE, EXPENSE = 'ASSET', 'LIAB', 'EQUITY', 'REV', 'EXP'
    TYPES = [(ASSET, '자산'), (LIABILITY, '부채'), (EQUITY, '자본'), (REVENUE, '수익'), (EXPENSE, '비용')]
    code = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=50)
    type = models.CharField(max_length=6, choices=TYPES)
    is_active = models.BooleanField(default=True, db_default=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(type__in=['ASSET', 'LIAB', 'EQUITY', 'REV', 'EXP']),
                                              name='ck_account_type')]
        ordering = ['code']

    @property
    def debit_normal(self):
        """차변이 늘어나는 쪽인 계정(자산·비용)."""
        return self.type in (self.ASSET, self.EXPENSE)

    def __str__(self):
        return f'{self.code} {self.name}'


class JournalEntry(Stamped):
    DRAFT, POSTED = 'DRAFT', 'POSTED'
    doc_no = models.CharField(max_length=20, unique=True)
    entry_date = models.DateField()
    status = models.CharField(max_length=6, choices=[(DRAFT, '작성'), (POSTED, '확정')], default=DRAFT,
                              db_default=DRAFT)
    # 어디서 온 분개인가(12장): 원천 문서 종류·id·처리 종류. 손으로 쓴 분개는 MANUAL.
    source_type = models.CharField(max_length=12, default='MANUAL', db_default='MANUAL')
    source_id = models.BigIntegerField(null=True, blank=True)
    memo = models.CharField(max_length=200, blank=True)
    reverses = models.OneToOneField('self', on_delete=models.PROTECT, null=True, blank=True,
                                    related_name='reversal')    # 역분개면 원래 전표

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(status__in=['DRAFT', 'POSTED']), name='ck_je_status'),
            # 원천 문서 하나에서 분개는 한 번만(역분개는 reverses 로 따로 둔다)
            models.UniqueConstraint(fields=['source_type', 'source_id'],
                                    condition=Q(source_id__isnull=False, reverses__isnull=True),
                                    name='uq_je_source'),
            # 기초잔액(OPENING) 전표는 회사에 하나뿐
            models.UniqueConstraint(fields=['source_type'], condition=Q(source_type='OPENING', reverses__isnull=True),
                                    name='uq_je_one_opening'),
        ]
        indexes = [models.Index(fields=['entry_date'], name='ix_je_date')]


class JournalLine(models.Model):
    entry = models.ForeignKey(JournalEntry, on_delete=models.CASCADE, related_name='lines')
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name='lines')
    debit = models.BigIntegerField(default=0)
    credit = models.BigIntegerField(default=0)
    partner = models.ForeignKey('masters.Partner', on_delete=models.PROTECT, null=True, blank=True,
                                related_name='+')     # 채권·채무 줄은 거래처를 적어 둔다(13장 대사)
    memo = models.CharField(max_length=100, blank=True)

    class Meta:
        constraints = [
            # 한 줄은 차변이든 대변이든 한쪽에만 0보다 큰 금액
            models.CheckConstraint(condition=(Q(debit__gt=0) & Q(credit=0)) | (Q(debit=0) & Q(credit__gt=0)),
                                   name='ck_jl_one_side'),
        ]
        indexes = [models.Index(fields=['account', 'entry'], name='ix_jl_account')]


class BookSetup(models.Model):
    """회계 전환 정보(한 줄뿐). 전환일부터의 거래만 분개한다. 그 전은 기초잔액 한 장으로."""
    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    start_date = models.DateField()
    opening = models.OneToOneField(JournalEntry, on_delete=models.PROTECT, related_name='+')

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(id=1), name='ck_book_setup_single')]
