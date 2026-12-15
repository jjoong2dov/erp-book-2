"""급여 시험용 요율과 작은 간이세액표. 실제 값이 아니라 손으로 검산하기 쉬운 '시험용' 값이다."""
import datetime as dt

from payroll import deduct as dd
from payroll import services as ps

Y27 = dt.date(2027, 1, 1)
CHECKED = dt.date(2026, 12, 15)


def test_rates():
    for key, value in [('HEALTH_RATE', '0.07'), ('LTC_RATE', '0.0091'), ('EMPINS_RATE', '0.018'),
                       ('EMPINS_FIRM_RATE', '0.0025'), ('NPS_MIN', '400000'), ('NPS_MAX', '6000000'),
                       ('HEALTH_MIN', '20000'), ('HEALTH_MAX', '8000000'), ('MEAL_LIMIT', '200000'), ('CHILD_TAX_1', '10000'), ('CHILD_TAX_2', '25000'),
                       ('CHILD_TAX_MORE', '15000')]:
        ps.set_rule(key, value, Y27, '시험용', CHECKED)
    dd.load_tax_table([(0, 2_000_000, [0, 0, 0]), (2_000_000, 3_000_000, [30_000, 20_000, 5_000]),
                       (3_000_000, 5_000_000, [100_000, 80_000, 40_000])], Y27, '시험용')


def test_profile(emp, start, **kw):
    return dd.set_profile(emp, start, **(dict(nps_base=2_090_500, health_base=2_090_000) | kw))


test_rates.__test__ = test_profile.__test__ = False
