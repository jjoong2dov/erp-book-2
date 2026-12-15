"""2권 10장: 1권 DB 의 배분 줄에는 배분한 날이 없다. 결제일을 넣는다(1권은 결제하는 날 바로 배분했다)."""
from django.db import migrations
from django.db.models import OuterRef, Subquery


def fill(apps, schema_editor):
    A = apps.get_model('finance', 'PaymentAllocation')
    P = apps.get_model('finance', 'Payment')
    A.objects.filter(alloc_date__isnull=True).update(
        alloc_date=Subquery(P.objects.filter(pk=OuterRef('payment_id')).values('paid_date')[:1]))


class Migration(migrations.Migration):
    dependencies = [('finance', '0003_remove_payment_ck_payment_purpose_and_more')]
    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
