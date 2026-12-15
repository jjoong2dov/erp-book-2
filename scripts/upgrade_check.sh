#!/bin/bash
# 1권 완성본(v2-start)으로 만든 DB 를 지금 코드로 옮겨도 숫자가 그대로인지 본다(2권 2장).
# 사용: scripts/upgrade_check.sh   (환경 변수 ERP_DB_* 와 PG* 는 미리)
set -euo pipefail
HERE=$(cd "$(dirname "$0")/.." && pwd)
PY=${PY:-$HERE/../.venv/bin/python}
DB=${UPG_DB:-upgrade_check}
OLD=$(mktemp -d)
trap 'git -C "$HERE" worktree remove --force "$OLD/erp" >/dev/null 2>&1; rm -rf "$OLD"' EXIT
git -C "$HERE" worktree add --detach "$OLD/erp" v2-start >/dev/null 2>&1
cp "$HERE/scripts/v1_year.py" "$OLD/v1_year.py"
dropdb --if-exists "$DB" 2>/dev/null; createdb "$DB"
( cd "$OLD/erp" && ERP_DB_NAME=$DB "$PY" manage.py migrate -v0 && ERP_DB_NAME=$DB "$PY" manage.py seed_demo -v0 \
  && ERP_DB_NAME=$DB "$PY" manage.py shell < "$OLD/v1_year.py" >/dev/null )
SUM="select 'voucher', count(*), sum(total), sum(paid) from finance_tradevoucher
 union all select 'payment', count(*), sum(amount), 0 from finance_payment
 union all select 'ledger', count(*), sum(qty), sum(amount) from inventory_stockledger
 union all select 'balance', count(*), sum(qty), sum(amount) from inventory_stockbalance
 union all select 'po', count(*), sum(total), 0 from purchase_purchaseorder
 union all select 'so', count(*), sum(total), 0 from sales_salesorder
 union all select 'approval', count(*), 0, 0 from approval_approvaldoc
 union all select 'audit', count(*), 0, 0 from common_auditlog
 union all select 'close', count(*), 0, 0 from finance_periodclose order by 1"
psql -X -At "$DB" -c "$SUM" > "$OLD/before.txt"
( cd "$HERE" && ERP_DB_NAME=$DB "$PY" manage.py migrate -v0 )
psql -X -At "$DB" -c "$SUM" > "$OLD/after.txt"
for f in before after; do [ "$(wc -l < "$OLD/$f.txt")" = 9 ] || { echo "합계가 9줄이 아닙니다($f)"; exit 1; }; done
if diff "$OLD/before.txt" "$OLD/after.txt"; then echo "옮기기 전후 숫자 같음 ($(wc -l < "$OLD/before.txt") 항목)"; else echo "숫자가 달라졌습니다"; exit 1; fi
( cd "$HERE" && ERP_DB_NAME=$DB "$PY" manage.py check_stock && ERP_DB_NAME=$DB "$PY" manage.py check_audit )
