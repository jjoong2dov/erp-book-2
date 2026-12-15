-- 2권 19장 실험용: 분개 10만 장(30만 줄). 이름이 _perf 로 끝나는 실험 DB 에서만 돈다.
\set ON_ERROR_STOP on
BEGIN;
DO $$ BEGIN IF current_database() NOT LIKE '%\_perf' THEN RAISE EXCEPTION '실험 DB(_perf)에서만 실행하세요'; END IF; END $$;
ALTER TABLE accounting_journalentry DISABLE TRIGGER USER;
ALTER TABLE accounting_journalline DISABLE TRIGGER USER;
INSERT INTO accounting_journalentry (doc_no, entry_date, status, source_type, source_id, memo, created_at, updated_at)
SELECT 'PERF-' || g, date '2025-01-01' + (g % 730), 'POSTED', 'PERF', g, '', now(), now() FROM generate_series(1, 100000) g;
INSERT INTO accounting_journalline (entry_id, account_id, debit, credit, memo)
SELECT e.id, a.id, v.d, v.c, '' FROM accounting_journalentry e
CROSS JOIN LATERAL (VALUES ('108', 1100, 0), ('401', 0, 1000), ('255', 0, 100)) v(code, d, c)
JOIN accounting_account a ON a.code = v.code WHERE e.source_type = 'PERF';
SET CONSTRAINTS ALL IMMEDIATE;      -- 미뤄 둔 외래키 검사를 끝내야 ALTER TABLE 을 할 수 있다
ALTER TABLE accounting_journalentry ENABLE TRIGGER USER;
ALTER TABLE accounting_journalline ENABLE TRIGGER USER;
COMMIT;
ANALYZE accounting_journalentry; ANALYZE accounting_journalline;
