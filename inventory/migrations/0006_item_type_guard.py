"""2권 18장: 재고 원장에 거래가 있거나 자재 명세서에 쓰인 품목은 재고 종류(= 재고 계정)를 바꿀 수 없다."""
from django.db import migrations

SQL = r"""
CREATE FUNCTION item_stock_type_guard() RETURNS trigger AS $$
BEGIN
  IF NEW.stock_type <> OLD.stock_type AND (
       EXISTS (SELECT 1 FROM inventory_stockledger WHERE item_id = OLD.id)
       OR EXISTS (SELECT 1 FROM inventory_bom WHERE product_id = OLD.id)
       OR EXISTS (SELECT 1 FROM inventory_bomline WHERE component_id = OLD.id)) THEN
    RAISE EXCEPTION '거래나 자재 명세서가 있는 품목 % 의 재고 종류는 바꿀 수 없습니다. 새 품목을 만드세요.', OLD.code USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER tr_item_stock_type BEFORE UPDATE OF stock_type ON masters_item
  FOR EACH ROW EXECUTE FUNCTION item_stock_type_guard();
"""
REVERSE = "DROP TRIGGER tr_item_stock_type ON masters_item; DROP FUNCTION item_stock_type_guard();"


class Migration(migrations.Migration):
    dependencies = [('inventory', '0005_assembly'), ('masters', '0003_item_stock_type')]
    operations = [migrations.RunSQL(SQL, REVERSE)]
