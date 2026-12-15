from django.db import migrations


def fill(apps, schema_editor):
    from payroll.seed import ensure_payroll
    ensure_payroll(apps.get_model('payroll', 'PayItem'), apps.get_model('payroll', 'PayRule'))


class Migration(migrations.Migration):
    dependencies = [('payroll', '0001_initial')]
    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
