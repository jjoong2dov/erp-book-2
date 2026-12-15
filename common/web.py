"""화면 공통: 데이터 범위 거르기, 업무 오류를 화면 메시지로."""
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme

from .services import BusinessError


def scope_of(user):
    if user.is_superuser:
        return 'ALL'
    ds = getattr(user, 'data_scope', None)
    return ds.scope if ds else 'OWN'


def scoped(qs, user):
    """내 것 / 내 부서 / 전체. 목록과 상세 모두 이걸 거쳐야 다른 부서 문서를 못 연다."""
    s = scope_of(user)
    if s == 'ALL':
        return qs
    if s == 'DEPT' and user.department_id:
        # 2권 4장: 문서를 만든 당시 부서가 "내 부서와 그 아래"에 있으면 보인다
        from accounts.tree import subtree_ids
        return qs.filter(dept_id__in=subtree_ids(user.department_id))
    return qs.filter(created_by=user)


def guarded(perm=None):
    """로그인 + 기능 권한 + 업무 오류 처리를 한 번에. perm 을 비우면 로그인만(2권 14장: 내 휴가처럼 모두 쓰는 화면)."""
    def deco(view):
        @login_required
        @permission_required(perm or (), raise_exception=True)
        @wraps(view)
        def inner(request, *a, **kw):
            try:
                return view(request, *a, **kw)
            except BusinessError as e:
                messages.error(request, str(e))
                back = request.META.get('HTTP_REFERER')
                # 직전 화면이 우리 사이트일 때만 돌아간다(바깥 주소로 보내지 않게)
                if not url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()},
                                                       require_https=request.is_secure()):
                    back = 'home'
                return redirect(back)
        return inner
    return deco


def wh_scoped(qs, user, field='warehouse'):
    """2권 9장: "내 창고"로 거르기. 창고 권한 줄이 없거나 전체 범위면 그대로."""
    if scope_of(user) == 'ALL':
        return qs
    ids = list(user.warehouse_access.values_list('warehouse_id', flat=True))
    return qs.filter(**{f'{field}_id__in' if field else 'id__in': ids}) if ids else qs
