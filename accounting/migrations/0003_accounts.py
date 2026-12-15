"""2권 11장: 계정과목 넣기(목록은 accounting/chart.py)."""
from django.db import migrations


def add(apps, schema_editor):
    from accounting.chart import ensure_chart
    ensure_chart(apps.get_model('accounting', 'Account'))


class Migration(migrations.Migration):
    dependencies = [('accounting', '0002_triggers')]
    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
