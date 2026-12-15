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
# 17장: 공제(직원 몫)와 사업주 부담. 0002 마이그레이션은 위 ITEMS 만 쓰므로 목록을 나눠 둔다.
DEDUCT_ITEMS = [
    ('EXTRA', '기타 지급', 'EARN', True, False, 80),
    ('NPS', '국민연금', 'DEDUCT', False, False, 110),
    ('HEALTH', '건강보험', 'DEDUCT', False, False, 120),
    ('LTC', '장기요양보험', 'DEDUCT', False, False, 130),
    ('EMPINS', '고용보험', 'DEDUCT', False, False, 140),
    ('INCTAX', '소득세', 'DEDUCT', False, False, 150),
    ('LOCTAX', '지방소득세', 'DEDUCT', False, False, 160),
    ('YEAREND', '연말정산', 'DEDUCT', False, False, 170),
    ('F_NPS', '국민연금(회사)', 'FIRM', False, False, 210),
    ('F_HEALTH', '건강보험(회사)', 'FIRM', False, False, 220),
    ('F_LTC', '장기요양보험(회사)', 'FIRM', False, False, 230),
    ('F_EMPINS', '고용보험(회사, 고용안정 포함)', 'FIRM', False, False, 240),
]
RULES = [
    ('MONTHLY_HOURS', '209', '예제 회사 규정: (주 40시간 + 주휴 8시간) × 365 ÷ 7 ÷ 12 = 208.6 → 209'),
    ('OT_RATE', '0.5', '근로기준법 제56조 제1항'),
    ('HOL_RATE', '0.5', '근로기준법 제56조 제2항 제1호'),
    ('HOL_OVER8_RATE', '1.0', '근로기준법 제56조 제2항 제2호'),
    ('NIGHT_RATE', '0.5', '근로기준법 제56조 제3항'),
]

# 17장: 공제 규칙 (키, 값, 시작, 끝나는 다음 날, 근거). 2027년 값이 법령에 나온 것은 국민연금뿐이라,
# 나머지는 2026년 말에서 닫는다 → 확정값을 넣기 전에 2027년 급여를 계산하면 멈춘다.
Y26, Y27, Y28 = dt.date(2026, 1, 1), dt.date(2027, 1, 1), dt.date(2028, 1, 1)
DEDUCT_RULES = [
    ('NPS_RATE', '0.0475', Y26, Y27, '국민연금법 부칙(보험료율 특례): 근로자·사용자 각각 2026년 1만분의 475'),
    ('NPS_RATE', '0.05', Y27, Y28, '국민연금법 부칙(보험료율 특례): 근로자·사용자 각각 2027년 1만분의 500'),
    ('HEALTH_RATE', '0.0719', Y26, Y27, '국민건강보험법 시행령 제44조(노사 절반씩: 법 제76조)'),
    ('LTC_RATE', '0.009448', Y26, Y27, '노인장기요양보험법 시행령 제4조'),
    ('EMPINS_RATE', '0.018', Y26, Y27, '고용산재보험료징수법 시행령 제12조 제1항 제2호(노사 절반씩)'),
    ('EMPINS_FIRM_RATE', '0.0025', Y26, Y27, '같은 조 제1항 제1호 가목(상시 150명 미만)'),
    ('LOCTAX_RATE', '0.1', Y26, None, '지방세법 제103조의13 제1항'),
]


def _items(PayItem, rows):
    for code, name, kind, taxable, ordinary, sort in rows:
        PayItem.objects.get_or_create(code=code, defaults=dict(name=name, kind=kind, taxable=taxable,
                                                               ordinary=ordinary, sort=sort))


def ensure_payroll(PayItem=None, PayRule=None):
    if PayItem is None:
        from .models import PayItem, PayRule
    from django.db.backends.postgresql.psycopg_any import DateRange
    _items(PayItem, ITEMS)
    for key, value, source in RULES:
        if not PayRule.objects.filter(key=key).exists():
            PayRule.objects.create(key=key, value=Decimal(value), period=DateRange(START, None), source=source,
                                   checked_on=CHECKED)


def ensure_deduct(PayItem=None, PayRule=None):
    if PayItem is None:
        from .models import PayItem, PayRule
    from django.db.backends.postgresql.psycopg_any import DateRange
    _items(PayItem, DEDUCT_ITEMS)
    for key, value, start, end, source in DEDUCT_RULES:
        if not PayRule.objects.filter(key=key, period__contains=start).exists():
            PayRule.objects.create(key=key, value=Decimal(value), period=DateRange(start, end), source=source,
                                   checked_on=CHECKED)
