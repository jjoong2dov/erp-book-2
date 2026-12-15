"""2권 11장: 분개 규칙을 DB 가 지킨다.

1) 확정(POSTED) 전표는 차변 합계 = 대변 합계, 줄 두 개 이상 — 줄이 여럿에 걸친 규칙이라
   지연 제약 트리거(DEFERRABLE INITIALLY DEFERRED)로 트랜잭션이 끝날 때(COMMIT 직전) 검사한다.
2) 확정한 전표와 그 줄은 고치거나 지울 수 없다 — 즉시 트리거. 줄을 넣을 때 전표 행을 FOR SHARE 로 잠가,
   다른 트랜잭션이 확정하는 중인 전표에 줄을 끼워 넣지 못하게 한다.
"""
from django.db import migrations

SQL = r"""
CREATE FUNCTION acc_check_balanced() RETURNS trigger AS $$
DECLARE eid bigint; st text; d bigint; c bigint; n int;
BEGIN
  IF TG_TABLE_NAME = 'accounting_journalentry' THEN eid := NEW.id;
  ELSIF TG_OP = 'DELETE' THEN eid := OLD.entry_id;
  ELSE eid := NEW.entry_id;
  END IF;
  SELECT status INTO st FROM accounting_journalentry WHERE id = eid;
  IF st IS DISTINCT FROM 'POSTED' THEN RETURN NULL; END IF;
  SELECT coalesce(sum(debit), 0), coalesce(sum(credit), 0), count(*) INTO d, c, n
    FROM accounting_journalline WHERE entry_id = eid;
  IF n < 2 OR d <> c THEN
    RAISE EXCEPTION '분개 전표 %: 차변 %, 대변 %, 줄 % — 차변과 대변이 같고 줄이 두 개 이상이어야 합니다', eid, d, c, n
      USING ERRCODE = '23514';
  END IF;
  RETURN NULL;
END $$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER tr_jl_balanced AFTER INSERT OR UPDATE OR DELETE ON accounting_journalline
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION acc_check_balanced();
CREATE CONSTRAINT TRIGGER tr_je_balanced AFTER INSERT OR UPDATE ON accounting_journalentry
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION acc_check_balanced();

CREATE FUNCTION acc_posted_immutable() RETURNS trigger AS $$
DECLARE st text;
BEGIN
  IF TG_TABLE_NAME = 'accounting_journalentry' THEN
    IF OLD.status = 'POSTED' THEN
      RAISE EXCEPTION '확정한 분개 전표 % 는 고치거나 지울 수 없습니다. 역분개하세요.', OLD.doc_no USING ERRCODE = '23514';
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
  END IF;
  IF TG_OP IN ('UPDATE', 'DELETE') THEN
    SELECT status INTO st FROM accounting_journalentry WHERE id = OLD.entry_id FOR SHARE;
    IF st = 'POSTED' THEN
      RAISE EXCEPTION '확정한 분개 전표의 줄은 고치거나 지울 수 없습니다.' USING ERRCODE = '23514';
    END IF;
  END IF;
  IF TG_OP IN ('INSERT', 'UPDATE') THEN
    SELECT status INTO st FROM accounting_journalentry WHERE id = NEW.entry_id FOR SHARE;
    IF st = 'POSTED' THEN
      RAISE EXCEPTION '확정한 분개 전표에는 줄을 더할 수 없습니다.' USING ERRCODE = '23514';
    END IF;
  END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER tr_je_immutable BEFORE UPDATE OR DELETE ON accounting_journalentry
  FOR EACH ROW EXECUTE FUNCTION acc_posted_immutable();
CREATE TRIGGER tr_jl_immutable BEFORE INSERT OR UPDATE OR DELETE ON accounting_journalline
  FOR EACH ROW EXECUTE FUNCTION acc_posted_immutable();
"""

REVERSE = """
DROP TRIGGER tr_jl_immutable ON accounting_journalline;
DROP TRIGGER tr_je_immutable ON accounting_journalentry;
DROP FUNCTION acc_posted_immutable();
DROP TRIGGER tr_je_balanced ON accounting_journalentry;
DROP TRIGGER tr_jl_balanced ON accounting_journalline;
DROP FUNCTION acc_check_balanced();
"""


class Migration(migrations.Migration):
    dependencies = [('accounting', '0001_initial')]
    operations = [migrations.RunSQL(SQL, REVERSE)]
