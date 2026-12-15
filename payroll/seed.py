"""2권 16장: 급여 항목과 가산 규칙의 처음 값. 여러 번 불러도 같은 결과.

가산율은 근로기준법 제56조 현행 본문(시행 2026-12-10)을 국가법령정보센터에서 2026-12-15 에 확인했다.
그보다 앞선 달을 계산하려면 그때의 값을 확인해 따로 넣는다.
"""
import datetime as dt
from decimal import Decimal

START = dt.date(2026, 12, 10)
CHECKED = dt.date(2026, 12, 15)

# 코드, 이름, 종류, 과세, 통상임금, 순서
ITEMS = [
    ('BASE', '기본급', 'EARN', True, True, 10),
    ('POSITION', '직책 수당', 'EARN', True, True, 20),
    ('MEAL', '식대', 'EARN', False, True, 30),
    ('OT_PAY', '연장 근로 수당', 'EARN', True, False, 40),
    ('HOL_PAY', '휴일 근로 수당(8시간까지)', 'EARN', True, False, 50),
    ('HOL_PAY8', '휴일 근로 수당(8시간 넘음)', 'EARN', True, False, 51),
    ('NIGHT_PAY', '야간 근로 가산', 'EARN', True, False, 60),
    ('ABSENT_DED', '지각·조퇴·결근', 'EARN', True, False, 70),      # 지급액을 줄이는 음수 줄
]
RULES = [
    ('MONTHLY_HOURS', '209', '예제 회사 규정: (주 40시간 + 주휴 8시간) × 365 ÷ 7 ÷ 12 = 208.6 → 209'),
    ('OT_RATE', '0.5', '근로기준법 제56조 제1항'),
    ('HOL_RATE', '0.5', '근로기준법 제56조 제2항 제1호'),
    ('HOL_OVER8_RATE', '1.0', '근로기준법 제56조 제2항 제2호'),
    ('NIGHT_RATE', '0.5', '근로기준법 제56조 제3항'),
]


def ensure_payroll(PayItem=None, PayRule=None):
    if PayItem is None:
        from .models import PayItem, PayRule
    from django.db.backends.postgresql.psycopg_any import DateRange
    for code, name, kind, taxable, ordinary, sort in ITEMS:
        PayItem.objects.get_or_create(code=code, defaults=dict(name=name, kind=kind, taxable=taxable,
                                                               ordinary=ordinary, sort=sort))
    for key, value, source in RULES:
        if not PayRule.objects.filter(key=key).exists():
            PayRule.objects.create(key=key, value=Decimal(value), period=DateRange(START, None), source=source,
                                   checked_on=CHECKED)
