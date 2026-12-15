"""2권 11장: 이 책이 쓰는 계정과목(부록 C). 회사마다 다르니 실제로는 세무 대리인·회계 담당자와 맞춘다."""
from django.db import migrations

ACCOUNTS = [
    ('103', '보통예금', 'ASSET'), ('108', '외상매출금', 'ASSET'), ('131', '선급금', 'ASSET'),
    ('135', '부가세대급금', 'ASSET'), ('146', '상품', 'ASSET'), ('150', '제품', 'ASSET'), ('153', '원재료', 'ASSET'),
    ('251', '외상매입금', 'LIAB'), ('253', '미지급금', 'LIAB'), ('254', '예수금', 'LIAB'),
    ('255', '부가세예수금', 'LIAB'), ('259', '선수금', 'LIAB'),
    ('331', '자본금', 'EQUITY'), ('375', '이월이익잉여금', 'EQUITY'),
    ('401', '상품매출', 'REV'), ('404', '제품매출', 'REV'),
    ('451', '상품매출원가', 'EXP'), ('455', '제품매출원가', 'EXP'),
    ('801', '급여', 'EXP'), ('811', '복리후생비', 'EXP'), ('817', '세금과공과', 'EXP'),
    ('820', '수선비', 'EXP'), ('831', '지급수수료', 'EXP'), ('830', '소모품비', 'EXP'),
    ('959', '재고자산감모손실', 'EXP'), ('907', '재고자산조정이익', 'REV'),
]


def add(apps, schema_editor):
    A = apps.get_model('accounting', 'Account')
    for code, name, t in ACCOUNTS:
        A.objects.get_or_create(code=code, defaults={'name': name, 'type': t})


class Migration(migrations.Migration):
    dependencies = [('accounting', '0002_triggers')]
    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
