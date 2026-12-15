import datetime as dt
from decimal import Decimal
from django.utils import timezone
from accounts.models import User
from common.services import BusinessError
from finance import services as fs
from hr import attendance as at, services as hs
from hr.models import Employee
from payroll import confirm as cf, deduct as dd, services as ps
D, seo = dt.date, User.objects.get(username='seo')
def t(d, h):
    return timezone.make_aware(dt.datetime.combine(d, dt.time(h)))

emps = list(Employee.objects.all())
for e in emps:
    ps.set_pay(e, 'BASE', 2_090_000, D(2027, 3, 1))
    dd.set_profile(e, D(2027, 3, 1), nps_base=2_090_000, health_base=2_090_000)
    for d in hs.workdays(e, D(2027, 3, 1), D(2027, 3, 31)):
        at.punch(e, t(d, 9), 'IN')
        at.punch(e, t(d, 18), 'OUT')
    at.compute_month(e, '202703')

fs.close_period('202703', seo, kind='ATTEND')
try:
    ps.run_payroll('202703', D(2027, 4, 10), seo)
except BusinessError as err:
    print('멈춤:', err)

why, y = '[연습용] 실제 값이 아님', D(2027, 1, 1)
for k, v in [('HEALTH_RATE', '0.07'), ('LTC_RATE', '0.0091'),
             ('EMPINS_RATE', '0.018'), ('EMPINS_FIRM_RATE', '0.0025'),
             ('NPS_MIN', '400000'), ('NPS_MAX', '6000000'),
             ('HEALTH_MIN', '20000'), ('HEALTH_MAX', '8000000')]:
    _ = ps.set_rule(k, Decimal(v), y, why, D(2026, 12, 15))

dd.load_tax_table([(0, 2_000_000, [0, 0]),
                   (2_000_000, 5_000_000, [30_000, 20_000])], y, why)
run = cf.confirm_payroll(ps.run_payroll('202703', D(2027, 4, 10), seo).pk, seo)
kim = Employee.objects.get(user__username='kim')
print('지급', ps.gross(run, kim), '공제', ps.total(run, kim, 'DEDUCT'),
      '받을 돈', ps.net(run, kim))

ps.set_pay(kim, 'BASE', 2_299_000, D(2027, 3, 16))    # 3월 16일부터 올랐어야 했다
c = cf.make_correction(run.pk, D(2027, 4, 20), '인상 빠뜨림', seo)
c = cf.confirm_payroll(c.pk, seo)
for l in c.lines.select_related('item').order_by('item__sort'):
    print(f'{l.item.name:12}{l.amount:>8,}')
