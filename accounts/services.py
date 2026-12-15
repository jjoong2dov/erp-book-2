"""6장: 퇴사 처리."""
from django.db import transaction
from django.db.models import F

from common.services import BusinessError, audit


@transaction.atomic
def retire(user, day, by):
    """퇴사 처리: 지우지 않고 비활성 + 퇴사일. 이미 열린 로그인도 다음 요청부터 끊긴다
    (Django 는 요청마다 사용자를 다시 읽고, 비활성 사용자는 로그인으로 보지 않는다).
    돌려주는 값: 이 사람 차례에서 멈춰 있는 결재 문서 목록 — 회수하고 결재선을 바꿔 다시 올려야 한다."""
    from approval.models import ApprovalLine
    if by is not None and user.pk == by.pk:
        raise BusinessError('자기 자신을 퇴사 처리할 수 없습니다.')
    if user.is_superuser and by is not None and not by.is_superuser:
        raise BusinessError('관리자 계정은 관리자만 막을 수 있습니다.')
    if not user.is_active:
        raise BusinessError('이미 퇴사 처리된 사용자입니다.')
    user.is_active, user.retired_at = False, day
    user.save(update_fields=['is_active', 'retired_at'])
    audit(by, 'RETIRE', user, after={'retired_at': day.isoformat()})
    return [l.doc for l in ApprovalLine.objects.select_related('doc').filter(
        approver=user, status='WAITING', doc__status='IN_PROGRESS', doc__current_step=F('step'))]


def lock_departments():
    """읽기(조회 화면)는 막지 않고, 부서를 바꾸는 다른 트랜잭션만 기다리게 하는 잠금.
    부서를 고치는 화면도 첫 UPDATE 전에 이것부터 부른다(고친 뒤에 잠그면 둘이 서로 기다린다)."""
    from django.db import connection
    with connection.cursor() as cur:
        cur.execute('LOCK TABLE accounts_department IN SHARE ROW EXCLUSIVE MODE')


@transaction.atomic
def move_department(dept, new_parent, by):
    """부서를 다른 부서 아래로 옮긴다(new_parent=None 이면 맨 위로).
    순환(자기 아래 부서 밑으로 옮기기)을 막는다. 두 사람이 동시에 A→B 밑, B→A 밑으로 옮기면
    각자 검사할 때는 순환이 없어 보이므로, 부서 표를 잠가 한 번에 한 사람만 옮기게 한다."""
    from .models import Department
    from .tree import ancestor_ids
    lock_departments()
    dept = Department.objects.get(pk=dept.pk)
    if new_parent is not None:
        new_parent = Department.objects.get(pk=new_parent.pk)
        if not new_parent.is_active:
            raise BusinessError('사용하지 않는 부서 밑으로 옮길 수 없습니다.')
        if dept.pk in ancestor_ids(new_parent.pk):
            raise BusinessError(f'{dept.name} 을(를) 자기 아래 부서인 {new_parent.name} 밑으로 옮길 수 없습니다.')
    before = dept.parent_id
    dept.parent = new_parent
    dept.save(update_fields=['parent'])
    audit(by, 'DEPT_MOVE', dept, before={'parent_id': before}, after={'parent_id': dept.parent_id})
    return dept


@transaction.atomic
def transfer(user, new_dept, by):
    """사람의 부서를 바꾼다. 이 사람이 전에 만든 문서의 부서(dept)는 바뀌지 않는다."""
    from accounts.models import User
    u = User.objects.select_for_update().get(pk=user.pk)
    if not new_dept.is_active:
        raise BusinessError('사용하지 않는 부서로 옮길 수 없습니다.')
    before = u.department_id
    u.department = new_dept
    u.save(update_fields=['department'])
    audit(by, 'TRANSFER', u, before={'department_id': before}, after={'department_id': new_dept.pk})
    return u
