from django import template

register = template.Library()


@register.filter
def attr(obj, name):
    v = getattr(obj, name)
    v = v() if callable(v) else v
    if v is True:
        return '예'
    if v is False:
        return '아니오'
    return v


@register.filter
def add_class(field, css='form-control'):
    if field.field.widget.__class__.__name__ in ('Select', 'SelectMultiple'):
        css = 'form-select'
    return field.as_widget(attrs={'class': css})


@register.filter
def won(v):
    try:
        return f'{int(v):,}'
    except (TypeError, ValueError):
        return v


KO = {'WAITING': '대기', 'APPROVED': '승인', 'REJECTED': '반려', 'SUBMIT': '올림', 'APPROVE': '승인', 'REJECT': '반려',
      'RECALL': '회수', 'REPLACE': '결재자 변경'}


@register.filter
def ko(v):
    """DB 에 적는 코드(WAITING 등)를 사람이 읽는 말로."""
    return KO.get(v, v)
