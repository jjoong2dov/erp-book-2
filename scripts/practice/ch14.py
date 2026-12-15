import datetime as dt
from django.utils import timezone
from accounts.models import User
from approval import services as ap
from hr import attendance as at
from hr.models import Employee
kim = Employee.objects.get(user__username='kim')
lee = User.objects.get(username='lee')
def t(d, h, m=0):
    return timezone.make_aware(dt.datetime(2027, 3, d, h, m))

def show(label):
    a = at.compute_day(kim, dt.date(2027, 3, 4))
    print(label, '소정', a.regular, '모자람', a.short,
          '연장', a.overtime, '야간', a.night)

at.punch(kim, t(4, 9), 'IN')
at.punch(kim, t(4, 22, 30), 'OUT')
show('신청 전:')
o = at.request_overtime(kim, dt.date(2027, 3, 4), t(4, 18), t(4, 23),
                        '신학기 발주', kim.user)
doc = ap.submit_auto('OT', o.pk, kim.user)
show('결재 중:')
ap.approve(doc.pk, lee)
show('승인 뒤:')
