"""2권 19장: 기초잔액 엑셀 업로드. 읽기 → 검증(미리 보기) → 한 번에 확정.

- 줄마다 문제를 모두 모아 보여 준다. 하나라도 문제가 있으면 확정할 수 없다(일부만 들어가는 일이 없다).
- 확정할 때 다시 검증한다. 미리 보기와 확정 사이에 기준 정보나 재고가 바뀌었을 수 있다.
- 엑셀이 흔히 일으키는 문제를 먼저 잡는다: 앞자리 0 이 사라진 코드, 수식, 쉼표 든 숫자, 빈 줄.
"""
import hashlib
import io
import re
import zipfile
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.utils import timezone
from openpyxl import load_workbook

from .models import UploadBatch
from .services import BusinessError, audit
from .web import wh_scoped

HEADERS = ['구분', '코드', '창고', '수량', '단가', '금액']
KINDS = {'재고': 'STOCK', '미수금': 'RECV', '미지급금': 'PAY'}
MAX_BYTES, MAX_UNZIPPED, MAX_ROWS = 5 * 1024 * 1024, 50 * 1024 * 1024, 5000

MAX_WON = 10 ** 13                                           # 한 칸의 상한(10조)
NUMBER = re.compile(r'(\d+|\d{1,3}(,\d{3})+)(\.\d+)?')


def read_rows(data):
    """엑셀 파일(bytes) → [{'no': 엑셀 줄 번호, 'cells': [글자…]}]. 숫자는 글자로 바꿔 보관한다."""
    if len(data) > MAX_BYTES:
        raise BusinessError('5MB 보다 큰 파일은 올릴 수 없습니다.')
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:        # xlsx 는 압축 파일이다. 풀었을 때 크기부터 본다
            if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
                raise BusinessError('압축을 풀면 너무 큰 파일입니다.')
        wb = load_workbook(io.BytesIO(data), read_only=True)
        ws = wb.worksheets[0]
        it = ws.iter_rows(max_col=len(HEADERS), values_only=True)
        head = [str(c or '').strip() for c in next(it, [])]
        if head != HEADERS:
            raise BusinessError(f'첫 줄 제목이 다릅니다. 이 순서여야 합니다: {", ".join(HEADERS)}')
        out = []
        for no, cells in enumerate(it, 2):
            if all(c is None or str(c).strip() == '' for c in cells):
                continue
            if len(out) >= MAX_ROWS:
                raise BusinessError(f'한 번에 {MAX_ROWS:,}줄까지만 올립니다.')
            # 코드 칸이 숫자면 앞자리 0 이 이미 사라졌을 수 있다 → 표시해 두고 검증에서 알린다
            out.append({'no': no, 'num_code': isinstance(cells[1], (int, float)),
                        'cells': ['' if c is None else str(c).strip() for c in cells]})
    except BusinessError:
        raise
    except Exception:
        raise BusinessError('엑셀 파일(.xlsx)을 읽지 못했습니다. 파일이 깨졌거나 형식이 다릅니다.')
    if not out:
        raise BusinessError('내용이 있는 줄이 없습니다.')
    return out


def _number(text, name, places, errors):
    """'1,200' 도 받는다. 0보다 크고 소수 자리가 places 이하여야 한다."""
    if text.startswith('='):
        errors.append(f'{name}: 수식이 들어 있습니다. 값으로 붙여 넣으세요')
        return None
    try:
        if not NUMBER.fullmatch(text):               # '1,5' 나 '1,,000' 을 15, 1000 으로 읽지 않는다
            raise InvalidOperation
        v = Decimal(text.replace(',', ''))
        if v <= 0 or v > MAX_WON:
            raise InvalidOperation
        if v != round(v, places):
            errors.append(f'{name}: 소수는 {places}자리까지입니다' if places else f'{name}: 정수여야 합니다')
            return None
        return v
    except InvalidOperation:
        errors.append(f'{name}: 0보다 큰 숫자가 아닙니다({text or "빈칸"})')
        return None


def validate(rows, user):
    """줄마다 해석한 값과 문제 목록을 붙여 돌려준다. DB 는 바꾸지 않는다. 맡은 창고가 정해진 사람은 그 창고만."""
    from finance.models import PartnerOpeningBalance, Payment, TradeVoucher
    from inventory.models import StockLedger, StockOpening
    from masters.models import Item, Partner, Warehouse
    items = {i.code: i for i in Item.objects.all()}
    whs = {w.code: w for w in wh_scoped(Warehouse.objects.all(), user, '')}
    partners = {p.code: p for p in Partner.objects.all()}
    traded = set(StockLedger.objects.values_list('item_id', 'warehouse_id').distinct()) | set(
        StockOpening.objects.values_list('item_id', 'warehouse_id'))
    opened = set(PartnerOpeningBalance.objects.values_list('partner_id', 'kind'))
    dealt = set(TradeVoucher.objects.values_list('partner_id', 'kind').distinct()) | {
        (p, 'SALES' if k == 'IN' else 'PURCHASE') for p, k in Payment.objects.filter(purpose='TRADE').values_list('partner_id', 'kind').distinct()}
    seen, out = {}, []
    for r in rows:
        kind_t, code, wh, qty_t, cost_t, amt_t = r['cells']
        e, v, key = [], {}, None
        kind = KINDS.get(kind_t)
        if kind is None:
            e.append(f'구분은 {"·".join(KINDS)} 중 하나입니다({kind_t or "빈칸"})')
        if r['num_code']:
            e.append('코드가 숫자로 저장돼 있습니다. 앞자리 0 이 사라질 수 있으니 칸 서식을 텍스트로 바꾸고 다시 적으세요')
        if kind == 'STOCK':
            item, w = items.get(code), whs.get(wh)
            if item is None:
                e.append(f'없는 품목 코드입니다({code or "빈칸"})')
            if w is None or not w.is_active:
                e.append(f'없거나 쓰지 않거나 맡지 않은 창고입니다({wh or "빈칸"})')
            qty, cost = _number(qty_t, '수량', 0, e), _number(cost_t, '단가', 4, e)
            if qty and cost and qty * cost > MAX_WON:
                e.append('수량 × 단가가 너무 큽니다. 수량과 단가를 확인하세요')
            if amt_t:
                e.append('재고 줄의 금액은 비워 두세요(수량 × 단가로 계산합니다)')
            if item and w:
                key = ('STOCK', item.pk, w.pk)
                if key[1:] in traded:
                    e.append('이미 기초 재고나 거래가 있는 품목·창고입니다')
                v = dict(item=item, warehouse=w, qty=qty, cost=cost, name=str(item))
        elif kind:
            p = partners.get(code)
            if p is None:
                e.append(f'없는 거래처 코드입니다({code or "빈칸"})')
            amt = _number(amt_t, '금액', 0, e)
            if wh or qty_t or cost_t:
                e.append('거래처 줄의 창고·수량·단가는 비워 두세요')
            if p:
                key = (kind, p.pk)
                if (p.pk, kind) in opened:
                    e.append('이미 기초잔액이 있는 거래처입니다')
                if (p.pk, 'SALES' if kind == 'RECV' else 'PURCHASE') in dealt:
                    e.append('이 ERP 에 이미 거래가 있는 거래처입니다. 지금 잔액을 기초잔액으로 넣으면 두 번 셉니다')
                v = dict(partner=p, amount=amt, name=str(p))
        if key:
            if key in seen:
                e.append(f'{seen[key]}번째 줄과 겹칩니다')
            else:
                seen[key] = r['no']
        out.append(dict(no=r['no'], cells=r['cells'], kind=kind, errors=e, **v))
    return out


def summary(checked):
    """미리 보기 아래쪽의 합계. 엑셀의 합계와 눈으로 맞춰 본다."""
    from .money import won
    ok = [c for c in checked if not c['errors']]
    return dict(rows=len(checked), bad=len(checked) - len(ok),
                stock=sum(won(c['qty'] * c['cost']) for c in ok if c['kind'] == 'STOCK'),
                recv=sum(int(c['amount']) for c in ok if c['kind'] == 'RECV'),
                pay=sum(int(c['amount']) for c in ok if c['kind'] == 'PAY'))


def start_upload(name, data, as_of, user):
    sha = hashlib.sha256(data).hexdigest()
    if UploadBatch.objects.filter(sha256=sha, status='CONFIRMED').exists():
        raise BusinessError('이미 확정한 파일입니다.')
    return UploadBatch.objects.create(file_name=name[:200], sha256=sha, as_of=as_of, rows=read_rows(data),
                                      created_by=user)


def confirm_upload(batch_id, user):
    """전부 아니면 전무. 동시에 두 사람이 눌러도 한 번만 들어간다."""
    from finance.models import PartnerOpeningBalance
    from finance.services import ensure_period_open
    from inventory.models import StockOpening
    from inventory.services import post_openings
    try:
        with transaction.atomic():
            b = UploadBatch.objects.select_for_update().get(pk=batch_id)
            if b.status != 'PREVIEW':
                raise BusinessError('이미 확정한 업로드입니다.')
            ensure_period_open(b.as_of)
            from accounting.services import book_start
            if book_start() is not None:
                raise BusinessError('회계 전환(기초잔액 전표)을 한 뒤에는 올릴 수 없습니다. 재고 조정과 분개로 고치세요.')
            checked = validate(b.rows, user)
            bad = [c for c in checked if c['errors']]
            if bad:
                raise BusinessError(f'문제가 있는 줄이 {len(bad)}개 있어 확정하지 않았습니다(첫 줄: {bad[0]["no"]}번째 줄).')
            stock = []
            who = dict(created_by=user, updated_by=user)
            for c in checked:
                if c['kind'] == 'STOCK':
                    stock.append(StockOpening.objects.create(item=c['item'], warehouse=c['warehouse'], qty=int(c['qty']),
                                                             unit_cost=c['cost'], **who).pk)
                else:
                    PartnerOpeningBalance.objects.create(partner=c['partner'], kind=c['kind'],
                                                         amount=int(c['amount']), as_of=b.as_of, **who)
            if stock:
                post_openings(user, only=stock)   # 이 파일의 것만. 다른 사람이 넣어 둔 다른 창고의 것은 건드리지 않는다
            b.status, b.confirmed_at = 'CONFIRMED', timezone.now()
            b.save(update_fields=['status', 'confirmed_at'])
            audit(user, 'UPLOAD', b, after={'file': b.file_name, 'sha256': b.sha256, 'rows': len(checked)})
            return b
    except IntegrityError:
        raise BusinessError('그사이 같은 자료가 먼저 들어갔습니다. 미리 보기를 새로 고쳐 확인하세요.')
