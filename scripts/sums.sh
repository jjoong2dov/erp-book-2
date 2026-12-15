#!/bin/bash
# 옮기기 전후에 한 번씩 돌려 결과를 diff 로 견준다(2권 2장). 읽기만 한다.
# 사용: scripts/sums.sh DB이름 > 전.txt   (접속 정보는 PGHOST·PGUSER 같은 PG* 환경 변수)
set -euo pipefail
psql -X -v ON_ERROR_STOP=1 -At "${1:?DB 이름을 적으세요}" <<'SQL'
select 'voucher', count(*), sum(total), sum(paid) from finance_tradevoucher
 union all select 'payment', count(*), sum(amount), 0 from finance_payment
 union all select 'ledger', count(*), sum(qty), sum(amount) from inventory_stockledger
 union all select 'balance', count(*), sum(qty), sum(amount) from inventory_stockbalance
 union all select 'po', count(*), sum(total), 0 from purchase_purchaseorder
 union all select 'so', count(*), sum(total), 0 from sales_salesorder
 union all select 'approval', count(*), 0, 0 from approval_approvaldoc
 union all select 'audit', count(*), 0, 0 from common_auditlog
 union all select 'close', count(*), 0, 0 from finance_periodclose order by 1;
SQL
