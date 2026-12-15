from django.contrib.auth.models import AbstractUser
from django.db import models


class Department(models.Model):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=100)
    # 위 부서(2권 4장부터 사용). 비어 있으면 맨 위.
    parent = models.ForeignKey('self', on_delete=models.PROTECT, null=True, blank=True,
                               related_name='children')
    is_active = models.BooleanField(default=True, db_default=True)
    # 2권 7장: 부서장(결재선 자동 지정에 쓴다). 문자열로 가리키는 이유: User 가 아래에 정의된다.
    head = models.ForeignKey('User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    class Meta:
        constraints = [models.CheckConstraint(condition=~models.Q(parent=models.F('id')),
                                              name='ck_dept_not_own_parent')]

    def __str__(self):
        return self.name


class User(AbstractUser):
    employee_no = models.CharField(max_length=20, unique=True, null=True, blank=True)
    department = models.ForeignKey(Department, on_delete=models.PROTECT, null=True, blank=True,
                                   related_name='members')
    position_code = models.CharField(max_length=30, blank=True)  # 공통 코드 POSITION
    retired_at = models.DateField(null=True, blank=True)

    def __str__(self):
        """화면에는 아이디 대신 '김구매'처럼 성+이름으로(이름이 없으면 아이디)."""
        return f'{self.last_name}{self.first_name}' or self.username


class DataScope(models.Model):
    """데이터 범위: 이 사용자가 남의 문서를 어디까지 볼 수 있나."""
    OWN, DEPT, ALL = 'OWN', 'DEPT', 'ALL'
    CHOICES = [(OWN, '내 것'), (DEPT, '내 부서'), (ALL, '전체')]
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='data_scope')
    scope = models.CharField(max_length=4, choices=CHOICES, default=OWN, db_default=OWN)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(scope__in=['OWN', 'DEPT', 'ALL']),
                                              name='ck_data_scope')]
