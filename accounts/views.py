"""2권 4장 화면: 부서 트리와 옮기기, 부서장."""
import datetime as dt

from django import forms
from django.shortcuts import get_object_or_404
from django.urls import reverse

from common.screens import Pick, form_page, show_list
from common.services import BusinessError, audit
from common.web import guarded
from hr.models import DeptAssignment

from . import services as sv
from .models import Department, User


def tree_rows():
    """[(깊이, 부서)] 위 부서 바로 아래에 자식이 오게."""
    kids = {}
    for d in Department.objects.select_related('head').order_by('code'):
        kids.setdefault(d.parent_id, []).append(d)
    out = []

    def walk(pid, depth):
        for d in kids.get(pid, []):
            out.append((depth, d))
            walk(d.pk, depth + 1)
    walk(None, 0)
    return out


@guarded('accounts.view_department')
def dept_tree(request):
    edit = request.user.has_perm('accounts.change_department')
    rows = [['　' * depth + ('└ ' if depth else '') + d.name, d.code,
             str(d.head) if d.head else '(없음)', d.members.filter(is_active=True).count(),
             d.is_active, ('고치기', reverse('dept_edit', args=[d.pk])) if edit else ''] for depth, d in tree_rows()]
    return show_list(request, '부서', ['부서', '코드', '부서장', '사람', '사용', ''], rows,
                     new=('새 부서', reverse('dept_new')) if edit else None,
                     note='부서를 옮겨도 이미 만든 문서의 부서는 바뀌지 않습니다.')


class DeptForm(forms.Form):
    code = forms.CharField(max_length=20, label='코드')
    name = forms.CharField(max_length=100, label='이름')
    parent = Pick(Department.objects.filter(is_active=True).order_by('code'), '위 부서(비우면 맨 위)', required=False)
    head = Pick(User.objects.filter(is_active=True).order_by('username'), '부서장(결재선에 쓰입니다)', required=False)
    is_active = forms.BooleanField(label='사용', required=False, initial=True)


@guarded('accounts.change_department')
def dept_edit(request, pk=None):
    d = get_object_or_404(Department, pk=pk) if pk else None
    start = {k: getattr(d, k) for k in ('code', 'name', 'parent', 'head', 'is_active')} if d else None

    def do(c):
        nonlocal d
        sv.lock_departments()
        if d and not c['is_active'] and (d.members.filter(is_active=True).exists() or d.children.filter(is_active=True).exists()):
            raise BusinessError('사람이나 아래 부서가 있는 부서는 사용 중지할 수 없습니다.')
        if d and not c['is_active'] and DeptAssignment.objects.filter(department=d, period__endswith__gt=dt.date.today()).union(
                DeptAssignment.objects.filter(department=d, period__endswith=None)).exists():
            raise BusinessError('이 부서에 소속된(또는 발령이 잡힌) 직원이 있어 사용 중지할 수 없습니다.')   # 계정 없는 직원도 본다
        if d is None:
            d = Department.objects.create(code=c['code'], name=c['name'], is_active=c['is_active'], head=c['head'])
            audit(request.user, 'CREATE', d, after={'code': d.code})
        else:
            before = {'code': d.code, 'name': d.name, 'head_id': d.head_id, 'is_active': d.is_active}
            d.code, d.name, d.head, d.is_active = c['code'], c['name'], c['head'], c['is_active']
            d.save(update_fields=['code', 'name', 'head', 'is_active'])
            audit(request.user, 'UPDATE', d, before=before, after={'code': d.code, 'name': d.name, 'head_id': d.head_id,
                                                                   'is_active': d.is_active})
        if d.parent_id != (c['parent'].pk if c['parent'] else None):
            sv.move_department(d, c['parent'], request.user)
        return 'dept_tree'
    return form_page(request, DeptForm(request.POST or None, initial=start), '부서 고치기' if pk else '새 부서', do)
