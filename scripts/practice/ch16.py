import datetime as dt
from django.utils import timezone
from accounts.models import User
from approval import services as ap
from hr import attendance as at, services as hs
from hr.models import Employee
from payroll import services as ps
D, kim = dt.date, Employee.objects.get(user__username='kim')
def t(d, h, m=0):
    return timezone.make_aware(dt.datetime.combine(d, dt.time(h, m)))

ps.set_pay(kim, 'BASE', 2_090_000, D(2027, 3, 1))
o = at.request_overtime(kim, D(2027, 3, 4), t(D(2027, 3, 4), 18), t(D(2027, 3, 4), 23),
                        '신학기 발주', kim.user)
ap.approve(ap.submit_auto('OT', o.pk, kim.user).pk, User.objects.get(username='lee'))
for d in hs.workdays(kim, D(2027, 3, 1), D(2027, 3, 31)):
    at.punch(kim, t(d, 9, 30 if d.day == 16 else 0), 'IN')       # 16일 30분 지각
    at.punch(kim, t(d, 23 if d.day == 4 else 18), 'OUT')         # 4일 5시간 연장

at.compute_month(kim, '202703')
for code, amount, why in ps.compute_employee(kim, '202703'):
    print(f'{code:11}{amount:>10,}  {why}')
