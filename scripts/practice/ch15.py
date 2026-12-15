import datetime as dt
from django.utils import timezone
from accounts.models import Department, User
from approval import services as ap
from common.services import BusinessError
from hr import attendance as at, leave as lv, services as hs
from hr.models import WorkSchedule
admin, lee = User.objects.get(username='admin'), User.objects.get(username='lee')
new = User.objects.create_user('jung', department=Department.objects.get(code='BUY'))
e = hs.hire('E101', '정물류', new.department, dt.date(2027, 1, 4),
            WorkSchedule.objects.get(), admin, user=new)
def t(d, h):
    return timezone.make_aware(dt.datetime.combine(d, dt.time(h)))

for d in hs.workdays(e, dt.date(2027, 1, 4), dt.date(2027, 3, 3)):
    if d != dt.date(2027, 2, 10):                # 2월 10일 하루 결근
        at.punch(e, t(d, 9), 'IN')
        at.punch(e, t(d, 18), 'OUT')
    at.compute_day(e, d)

for g in lv.grant_until(e, dt.date(2027, 3, 4)):
    print(g.grant_date, g.days, '일', g.note, '만료', g.expire_date)

r = lv.request_leave(e, dt.date(2027, 3, 8), dt.date(2027, 3, 9), 'DAY', '', new)
doc = ap.submit_auto('LV', r.pk, new)
try:
    ap.approve(doc.pk, lee)
except BusinessError as err:
    print('승인 거부:', err)

ap.recall(doc.pk, new)
r = lv.request_leave(e, dt.date(2027, 3, 10), dt.date(2027, 3, 10), 'AM', '', new)
ap.approve(ap.submit_auto('LV', r.pk, new).pk, lee)
print('오전 반차 뒤 남은 연차', lv.balance(e, dt.date(2027, 3, 10)))
