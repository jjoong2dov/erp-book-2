"""공제 항목·규칙의 처음 값과, 확정한 급여를 고치지 못하게 하는 트리거."""
from django.db import migrations

SQL = r"""
CREATE FUNCTION pay_confirmed_immutable() RETURNS trigger AS $$
DECLARE st text; rid bigint;
BEGIN
  IF TG_TABLE_NAME = 'payroll_payrollrun' THEN
    IF OLD.status = 'CONFIRMED' THEN
      RAISE EXCEPTION '확정한 급여 % 은(는) 고치거나 지울 수 없습니다. 정정 급여를 만드세요.', OLD.yyyymm USING ERRCODE = '23514';
    END IF;
  ELSE
    IF TG_OP = 'INSERT' THEN rid := NEW.run_id; ELSE rid := OLD.run_id; END IF;
    SELECT status INTO st FROM payroll_payrollrun WHERE id = rid FOR SHARE;
    IF st = 'CONFIRMED' THEN
      RAISE EXCEPTION '확정한 급여의 줄은 바꿀 수 없습니다.' USING ERRCODE = '23514';
    END IF;
    IF TG_OP = 'UPDATE' AND NEW.run_id <> OLD.run_id THEN
      RAISE EXCEPTION '급여 줄을 다른 급여로 옮길 수 없습니다.' USING ERRCODE = '23514';
    END IF;
  END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER tr_pay_run_immutable BEFORE UPDATE OR DELETE ON payroll_payrollrun
  FOR EACH ROW EXECUTE FUNCTION pay_confirmed_immutable();
CREATE TRIGGER tr_pay_line_immutable BEFORE INSERT OR UPDATE OR DELETE ON payroll_payline
  FOR EACH ROW EXECUTE FUNCTION pay_confirmed_immutable();
"""
REVERSE = """
DROP TRIGGER tr_pay_line_immutable ON payroll_payline;
DROP TRIGGER tr_pay_run_immutable ON payroll_payrollrun;
DROP FUNCTION pay_confirmed_immutable();
"""


def fill(apps, schema_editor):
    from payroll.seed import ensure_deduct
    ensure_deduct(apps.get_model('payroll', 'PayItem'), apps.get_model('payroll', 'PayRule'))


class Migration(migrations.Migration):
    dependencies = [('payroll', '0003_deduct')]
    operations = [migrations.RunPython(fill, migrations.RunPython.noop), migrations.RunSQL(SQL, REVERSE)]
