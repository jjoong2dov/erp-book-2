#!/usr/bin/env bash
# 2권 19장: 복구 연습. 가장 새 백업을 연습용 DB 에 되살리고 점검까지 돌린다(운영 DB 는 건드리지 않는다).
# 준비(한 번만): sudo -u postgres createdb --owner=erp erp_drill
# cron 예(매주 월요일 새벽 4시): 0 4 * * 1 /srv/erp/app/deploy/restore_drill.sh >> /srv/erp/backup/drill.log 2>&1
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
cd /
ENV_FILE=${ENV_FILE:-/srv/erp/erp.env}
if [ -f "$ENV_FILE" ]; then set -a; . "$ENV_FILE"; set +a; fi
BACKUP_DIR=${BACKUP_DIR:-/srv/erp/backup}
DRILL_DB=${DRILL_DB:-erp_drill}
MANAGE=${MANAGE:-$HERE/manage.sh}
case "$DRILL_DB" in *_drill) ;; *) echo "연습용 DB 이름은 _drill 로 끝나야 합니다: $DRILL_DB"; exit 1 ;; esac
export PGPASSWORD=${ERP_DB_PASSWORD:-}
DUMP=$(ls -1t "$BACKUP_DIR"/db-*.dump 2>/dev/null | head -1 || true)
[ -n "$DUMP" ] || { echo "백업 파일이 없습니다: $BACKUP_DIR"; exit 1; }
CONN=(-h "${ERP_DB_HOST:-localhost}" -p "${ERP_DB_PORT:-5432}" -U "${ERP_DB_USER:-erp}")
START=$(date +%s)
psql -X -q "${CONN[@]}" -d "$DRILL_DB" -v ON_ERROR_STOP=1 -c 'SET client_min_messages=warning; DROP SCHEMA public CASCADE; CREATE SCHEMA public;'
pg_restore "${CONN[@]}" -d "$DRILL_DB" --no-owner --exit-on-error "$DUMP"
ERP_DB_NAME=$DRILL_DB "$MANAGE" daily_check
echo "복구 연습 성공: $(basename "$DUMP") → $DRILL_DB, $(( $(date +%s) - START ))초"
