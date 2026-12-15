"""2권 3장: 금액 계산 규칙을 한곳에. 원 단위 정수, 계산 중간값은 Decimal.

- won(x)            : 원 미만 반올림(1권 재고 금액과 같은 규칙)
- cut(x, unit)      : unit 원 미만 버림(예: 4대 보험·원천세는 10원 미만 버림)
- split(total, ws)  : total 을 비율 ws 대로 나누되 합이 정확히 total 이 되게(남는 원은 큰 나머지 순)
"""
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal


def won(x):
    return int(Decimal(x).quantize(Decimal('1'), ROUND_HALF_UP))


def cut(x, unit=10):
    """unit 원 미만 버림. 음수는 0 쪽으로(절댓값을 버린 뒤 부호를 붙인다)."""
    x = Decimal(x)
    sign = -1 if x < 0 else 1
    q = (abs(x) / unit).quantize(Decimal('1'), ROUND_DOWN)
    return sign * int(q) * unit


def split(total, weights):
    """total(정수)을 weights 비율로 나눈 정수 목록. 합 == total 을 보장한다.
    먼저 각자 몫을 버림으로 정하고, 모자란 원은 나머지가 큰 순서(같으면 앞 줄 먼저)로 1원씩 준다."""
    weights = [Decimal(w) for w in weights]
    s = sum(weights)
    if s <= 0 or min(weights) < 0:
        raise ValueError('비율은 0 이상이고 합이 0보다 커야 합니다.')
    sign = -1 if total < 0 else 1
    t = abs(int(total))
    raw = [Decimal(t) * w / s for w in weights]
    base = [int(r.quantize(Decimal('1'), ROUND_DOWN)) for r in raw]
    rest = t - sum(base)
    order = sorted(range(len(raw)), key=lambda i: (-(raw[i] - base[i]), i))
    for i in order[:rest]:
        base[i] += 1
    return [sign * b for b in base]
