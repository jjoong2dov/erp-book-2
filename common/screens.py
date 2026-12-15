"""2권 화면 공통 틀: 목록 한 장, 입력 한 장, 문서 상세 한 장.
업무 규칙은 여기 없다. 화면은 값을 받아 서비스 함수를 부르고, 거부 이유를 사람에게 보여 줄 뿐이다."""
import datetime as dt

from django import forms
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render

from .services import BusinessError


class DateField(forms.DateField):
    def __init__(self, label, **kw):
        super().__init__(label=label, widget=forms.DateInput(attrs={'type': 'date'}), **kw)


class Pick(forms.ModelChoiceField):
    """고르기 칸. 목록은 요청마다 새로 읽는다."""
    def __init__(self, queryset, label, **kw):
        super().__init__(queryset, label=label, **kw)


def month_of(request, name='m'):
    """주소의 ?m=2027-04 → '202704'. 잘못된 값이면 이번 달."""
    try:
        return dt.datetime.strptime(request.GET.get(name, ''), '%Y-%m').strftime('%Y%m')
    except ValueError:
        return dt.date.today().strftime('%Y%m')


def show_list(request, title, headers, rows, new=None, month=None, note='', links=()):
    """rows: 칸 값의 목록. 숫자는 쉼표를 찍어 오른쪽에, (글자, 주소) 는 링크로 보인다. new·links: (이름, 주소)"""
    rows = [[_cell(c) for c in r] for r in rows]
    return render(request, 'erp/v2_list.html', dict(
        title=title, headers=_heads(headers, rows), rows=rows, new=new, note=note, links=links,
        month=f'{month[:4]}-{month[4:]}' if month else ''))


def show_doc(request, title, badge='', facts=(), tables=(), actions=(), note='', month=None):
    """facts: [(이름, 값)], tables: [(제목, 머리, 줄들)],
    actions: [dict(label, url, fields=[(이름, 설명, 종류, 처음 값)], style)] — 모두 POST 로 보낸다."""
    return render(request, 'erp/v2_doc.html', dict(
        title=title, badge=badge, month=f'{month[:4]}-{month[4:]}' if month else '', facts=[(k, _cell(v)) for k, v in facts], note=note, actions=actions,
        tables=[(t, _heads(h, cells), cells) for t, h, rows in tables
                for cells in [[[_cell(c) for c in r] for r in rows]]]))


def _heads(names, rows):
    """칸 제목도 값과 같은 쪽에 붙인다: 숫자가 들어 있는 칸이면 오른쪽."""
    return [dict(text=n, num=any(len(r) > i and r[i].get('num') for r in rows)) for i, n in enumerate(names)]


def _cell(v):
    if isinstance(v, tuple):
        return dict(text=v[0], url=v[1])
    if isinstance(v, bool):
        return dict(text='예' if v else '아니오')
    if isinstance(v, int):
        return dict(text=f'{v:,}', num=True)
    return dict(text='' if v is None else v)


def form_page(request, form, title, do, done='저장했습니다.'):
    """입력 화면. do(깨끗한 값) 이 돌아갈 주소(redirect 인자)를 준다.
    업무 규칙에 걸리면 넣던 값을 지우지 않고 이유만 위에 보여 준다."""
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                to = do(form.cleaned_data)
        except BusinessError as e:
            form.add_error(None, str(e))
        except IntegrityError:
            form.add_error(None, '이미 있는 값이거나 기간이 겹칩니다. 목록을 확인하세요.')
        else:
            messages.success(request, done)
            return redirect(*to) if isinstance(to, tuple) else redirect(to)
    return render(request, 'erp/form.html', dict(form=form, title=title))


def post_int(request, name):
    """화면의 단추 옆 작은 칸에서 온 정수."""
    try:
        return int((request.POST.get(name) or '').replace(',', ''))
    except ValueError:
        raise BusinessError('숫자를 정확히 넣으세요.')


def post_day(request, name='day'):
    try:
        return dt.date.fromisoformat(request.POST.get(name, ''))
    except ValueError:
        raise BusinessError('날짜를 고르세요.')


def today():
    return dt.date.today().isoformat()
