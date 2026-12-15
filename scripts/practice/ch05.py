import datetime as dt
from accounts.models import Department, User
from hr import services as hs
from hr.models import Employee, Holiday
seo = User.objects.get(username='seo')
kim = Employee.objects.get(user__username='kim')
Holiday.objects.create(day=dt.date(2027, 3, 1), name='삼일절', kind='PUBLIC')
hs.transfer(kim, Department.objects.get(code='SALES'), dt.date(2027, 3, 15), seo)
for day in (dt.date(2027, 3, 14), dt.date(2027, 3, 15)):
    print(day, hs.assignment_on(kim, day).department.name)

hs.add_absence(kim, dt.date(2027, 3, 22), dt.date(2027, 3, 26), '개인 휴직', seo)
days = hs.workdays(kim, dt.date(2027, 3, 1), dt.date(2027, 3, 31))
print('3월 근무일', len(days), '일, 첫날', days[0])
