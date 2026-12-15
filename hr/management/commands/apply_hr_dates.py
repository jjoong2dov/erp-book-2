"""2권 5장: 날짜가 된 인사 처리를 매일 새벽 한 번 반영한다(발령 → 계정 부서, 퇴사 → 계정 막기).
python manage.py apply_hr_dates   (여러 번 실행해도 같은 결과)"""
import datetime as dt

from django.core.management.base import BaseCommand
from django.db import transaction

from hr.services import apply_dates


class Command(BaseCommand):
    help = '오늘 시작하는 발령과 어제 끝난 퇴사를 로그인 계정에 반영'

    def handle(self, *a, **kw):
        with transaction.atomic():
            moved, blocked = apply_dates(dt.date.today())
        self.stdout.write(f'부서가 바뀐 계정 {moved}개, 막은 계정 {len(blocked)}개')
        for e, stuck in blocked:
            if stuck:
                self.stdout.write(f'{e} 차례에서 멈춘 결재 {len(stuck)}건: ' + ', '.join(d.title for d in stuck))
