"""2권 19장: 매일 아침 점검을 한 번에. 문제가 하나라도 있으면 종료 코드 1(cron 이 알림을 보내기 좋게).
python manage.py daily_check [--backup-dir /srv/erp/backup]"""
import sys
import time
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction


def problems(backup_dir=None, now=None):
    from accounting.reports import reconcile_books
    from inventory.services import reconcile

    from .check_audit import missing
    out = []
    # 여러 표를 차례로 읽으므로, 읽는 사이 거래가 끼어들어 생기는 가짜 차이를 막는다
    with transaction.atomic():
        from django.db import connection
        with connection.cursor() as c:
            # 거래 확정과 같은 순서(마감 표 → 재고 잔액)로 잠가야 교착이 없다. 마감 표의 이 잠금은
            # ensure_period_open 의 SHARE 잠금과 부딪치므로, 입출고뿐 아니라 수금·지급도 점검 동안 기다린다
            c.execute('LOCK TABLE finance_periodclose IN SHARE ROW EXCLUSIVE MODE')
            c.execute('LOCK TABLE inventory_stockbalance IN SHARE MODE')
        out += [f'재고: 품목 {i} 창고 {w} 잔액 {b} / 원장 {l}' for (i, w), b, l in reconcile()]
        out += [f'장부: {code} {name} 장부 {book:,}원 / 업무 {work:,}원' for code, name, book, work in reconcile_books()]
        out += [f'감사 기록 없음: {t} {no}' for t, _, no in missing()]
    if backup_dir:
        dumps = sorted(Path(backup_dir).glob('db-*.dump'), key=lambda p: p.stat().st_mtime)
        if not dumps:
            out.append('백업 파일이 없습니다.')
        elif (now or time.time()) - dumps[-1].stat().st_mtime > 26 * 3600:
            out.append(f'마지막 백업이 하루가 넘었습니다: {dumps[-1].name}')
    return out


class Command(BaseCommand):
    help = '재고·장부·감사 기록·백업 점검'

    def add_arguments(self, p):
        p.add_argument('--backup-dir')

    def handle(self, *a, backup_dir, **kw):
        rows = problems(backup_dir)
        for r in rows:
            self.stdout.write(r)
        if rows:
            self.stdout.write(self.style.ERROR(f'문제 {len(rows)}건'))
            sys.exit(1)
        self.stdout.write(self.style.SUCCESS('점검 이상 없음'))
