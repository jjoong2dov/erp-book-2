"""2권 2·4장: 이미 있는 문서에 '만든 당시 부서'를 채운다.
1권 DB 에는 그 기록이 없으므로, 옮기는 시점의 작성자 부서를 넣는다(가장 가까운 값).
거꾸로 돌릴 때는 비우기만 하면 된다."""
from django.db import migrations


def fill(apps, schema_editor):
    Doc = apps.get_model('purchase', 'PurchaseOrder')
    for d in Doc.objects.filter(dept__isnull=True, created_by__department__isnull=False).select_related(
            'created_by__department'):
        d.dept_id = d.created_by.department_id
        d.dept_name = d.created_by.department.name
        d.save(update_fields=['dept', 'dept_name'])


def unfill(apps, schema_editor):
    apps.get_model('purchase', 'PurchaseOrder').objects.update(dept=None, dept_name='')


class Migration(migrations.Migration):
    dependencies = [('purchase', '0002_purchaseorder_dept_purchaseorder_dept_name'), ('accounts', '0004_department_ck_dept_not_own_parent')]
    operations = [migrations.RunPython(fill, unfill)]
