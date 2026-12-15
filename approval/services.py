from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from common.services import BusinessError

from .models import ApprovalCC, ApprovalDoc, ApprovalHistory, ApprovalLine, ApprovalRule, Delegation
from .registry import kind_of


def submit(po_id, approvers, user, comment=''):
    """발주를 결재에 올린다(1권 함수 이름 그대로). approvers: 순서대로 결재할 사용자 목록."""
    return submit_doc('PO', po_id, approvers, user, comment)


@transaction.atomic
def submit_doc(kind_code, target_id, approvers, user, comment=''):
    """사람이 고른 결재선으로 올린다. 결재선 규칙을 쓰는 종류면 거부한다(화면을 거치지 않아도 규칙을 피해 갈 수 없게)."""
    if has_rules(kind_code):
        raise BusinessError('결재선 규칙을 쓰는 문서입니다. 결재자를 직접 고를 수 없습니다.')
    return _submit(kind_code, target_id, approvers, user, comment)


def _submit(kind_code, target_id, approvers, user, comment):
    k = kind_of(kind_code)
    if not approvers:
        raise BusinessError('결재자를 한 명 이상 지정하세요.')
    if len({a.pk for a in approvers}) != len(approvers):
        raise BusinessError('같은 사람을 결재선에 두 번 넣을 수 없습니다.')
    if any(a.pk == user.pk for a in approvers):
        raise BusinessError('자기 문서를 직접 결재할 수 없습니다.')
    if any(not a.is_active for a in approvers):
        raise BusinessError('퇴사했거나 사용 중지된 결재자가 있습니다.')
    if k.get(target_id).created_by_id != user.pk:
        raise BusinessError('작성자만 결재에 올릴 수 있습니다.')
    target = k.submit(target_id, user)
    doc = ApprovalDoc.objects.create(kind=k.code, **{k.field: target}, title=k.title(target),
                                     drafter=user, created_by=user, updated_by=user)
    for step, a in enumerate(approvers, 1):
        ApprovalLine.objects.create(doc=doc, step=step, approver=a)
    ApprovalHistory.objects.create(doc=doc, actor=user, action='SUBMIT', comment=_fit(comment))
    return doc


def _fit(comment):
    """의견 앞에 규칙 이름이나 [대결] 을 붙인 길이까지 본다. 넘치면 DB 오류 대신 사람이 읽을 말로 멈춘다."""
    if len(comment) > 200:
        raise BusinessError('의견이 너무 깁니다. 130자 안으로 줄여 주세요.')
    return comment


def target_id(doc):
    return getattr(doc, kind_of(doc.kind).field + '_id')


def _lock(doc_id):
    doc = ApprovalDoc.objects.select_for_update().get(pk=doc_id)
    if doc.status != 'IN_PROGRESS':
        raise BusinessError('이미 끝난 결재입니다.')
    return doc


def _acting_for(line, user):
    """user 가 이 줄을 처리할 수 있나. 본인이면 '', 대결이면 '[대결] ', 아니면 오류."""
    if line.approver_id == user.pk:
        return ''
    if line.doc.drafter_id == user.pk:      # 팀장이 팀원에게 맡긴 동안, 그 팀원이 올린 문서
        raise BusinessError('자기가 올린 문서는 대신 결재할 수 없습니다.')
    if line.approver_id not in owners_for(user):
        raise BusinessError('지금 결재할 차례가 아닙니다.')
    # 두 사람이 보라고 만든 결재선을 한 사람이 두 번 승인해 끝내지 못하게 한다
    if line.doc.lines.exclude(pk=line.pk).filter(Q(approver=user) | Q(acted_by=user)).exists():
        raise BusinessError('이 결재선의 다른 단계에 있는 사람은 대신 결재할 수 없습니다. 결재자를 바꾸세요.')
    return '[대결] '


def can_act(line, user):
    """지금 이 줄을 처리할 수 있나(받은 결재함과 승인 단추가 쓴다)."""
    try:
        _acting_for(line, user)
    except BusinessError:
        return False
    return True


@transaction.atomic
def approve(doc_id, user, comment=''):
    doc = _lock(doc_id)
    line = doc.lines.get(step=doc.current_step)
    mark = _acting_for(line, user)
    comment = _fit(mark + comment)
    line.status, line.acted_at, line.comment, line.acted_by = 'APPROVED', timezone.now(), comment, user
    line.save()
    ApprovalHistory.objects.create(doc=doc, actor=user, action='APPROVE', comment=comment)
    if doc.lines.filter(step__gt=doc.current_step).exists():
        doc.current_step += 1
        doc.save(update_fields=['current_step', 'updated_at'])
    else:
        doc.status = 'APPROVED'
        doc.save(update_fields=['status', 'updated_at'])
        kind_of(doc.kind).approved(target_id(doc), user)   # 마지막 승인 = 대상 문서의 승인 처리(같은 트랜잭션)
    return doc


@transaction.atomic
def reject(doc_id, user, comment):
    if not comment:
        raise BusinessError('반려 사유를 적어 주세요.')
    doc = _lock(doc_id)
    line = doc.lines.get(step=doc.current_step)
    comment = _fit(_acting_for(line, user) + comment)
    line.status, line.acted_at, line.comment, line.acted_by = 'REJECTED', timezone.now(), comment, user
    line.save()
    doc.status = 'REJECTED'
    doc.save(update_fields=['status', 'updated_at'])
    ApprovalHistory.objects.create(doc=doc, actor=user, action='REJECT', comment=comment)
    kind_of(doc.kind).rejected(target_id(doc), user)
    return doc


@transaction.atomic
def recall(doc_id, user):
    """회수: 올린 사람이, 아직 아무도 승인하지 않았을 때만."""
    doc = _lock(doc_id)
    if doc.drafter_id != user.pk:
        raise BusinessError('올린 사람만 회수할 수 있습니다.')
    if doc.lines.filter(status='APPROVED').exists():
        raise BusinessError('이미 승인한 사람이 있어 회수할 수 없습니다.')
    doc.status = 'RECALLED'
    doc.save(update_fields=['status', 'updated_at'])
    ApprovalHistory.objects.create(doc=doc, actor=user, action='RECALL')
    kind_of(doc.kind).recalled(target_id(doc), user)
    return doc


def owners_for(user):
    """오늘 user 가 대신 결재할 수 있는 사람들의 id. 맡긴 사람이 퇴사하면 위임도 끝난다."""
    return list(Delegation.objects.filter(delegate=user, period__contains=timezone.localdate(), owner__is_active=True)
                .values_list('owner_id', flat=True))


def inbox(user):
    """받은 결재: 내 차례인 진행 중 문서 + 오늘 내가 대결하는 사람의 차례인 문서."""
    owners = owners_for(user)
    return [l.doc for l in ApprovalLine.objects.select_related('doc').filter(
        approver_id__in=[user.pk] + owners, status='WAITING', doc__status='IN_PROGRESS',
        step=F('doc__current_step')).order_by('doc_id') if can_act(l, user)]


# ---- 2권 7장: 결재선 규칙 ----

def has_rules(kind_code):
    """규칙을 쓰는 종류인가. 중지한 규칙만 남았어도 True → 결재선을 고르게 하지 않고 '맞는 규칙 0개'로 멈춘다."""
    return ApprovalRule.objects.filter(kind=kind_code).exists()


def rule_for(kind_code, amount):
    rules = [r for r in ApprovalRule.objects.filter(kind=kind_code, is_active=True)
             if r.min_amount <= amount and (r.max_amount is None or amount < r.max_amount)]
    if len(rules) != 1:
        raise BusinessError(f'금액 {amount:,}원에 맞는 결재선 규칙이 {len(rules)}개입니다. 규칙을 확인하세요.')
    return rules[0]


def _head_above(dept, drafter):
    """dept 의 위 부서들 중 부서장이 있는 가장 가까운 부서장. 작성자가 그 부서장도 겸하면 더 위로 올라간다."""
    d = dept.parent if dept else None
    while d is not None:
        if d.head_id and d.head_id != drafter.pk:
            return d.head
        d = d.parent
    return None


def resolve_line(kind_code, target, drafter):
    """규칙대로 결재자 목록을 만든다. 작성자 본인은 빼고, 같은 사람이 겹치면 한 번만."""
    k = kind_of(kind_code)
    rule = rule_for(kind_code, k.amount(target))
    from accounts.models import Department
    # 부서장은 지금 DB 값으로(메모리에 들고 있던 옛 부서 객체를 믿지 않는다)
    dept = Department.objects.filter(pk=drafter.department_id).first()
    out = []
    for s in rule.steps.all():
        if s.who == 'TEAM_HEAD':
            who = dept.head if dept else None
            if who and who.pk == drafter.pk:             # 부서장 본인이 올리면 위 부서장이 본다
                who = _head_above(dept, drafter)
        elif s.who == 'UPPER_HEAD':
            who = _head_above(dept, drafter)
        else:
            who = s.user
        if who is None:
            raise BusinessError(f'{s.get_who_display()}이(가) 정해져 있지 않습니다. 부서장을 먼저 지정하세요.')
        if who.pk != drafter.pk and who.pk not in [a.pk for a in out]:
            out.append(who)
    if not out:
        raise BusinessError('결재할 사람이 없습니다(작성자 본인만 남았습니다).')
    return rule, out


@transaction.atomic
def submit_auto(kind_code, target_id, user, cc=(), comment=''):
    """규칙으로 결재선을 정해 올린다. 결재선은 이 순간 줄(ApprovalLine)로 굳는다(스냅숏) —
    나중에 규칙이나 부서장이 바뀌어도 이미 올린 문서의 결재선은 그대로다."""
    k = kind_of(kind_code)
    rule, approvers = resolve_line(kind_code, k.get(target_id), user)
    doc = _submit(kind_code, target_id, approvers, user, f'[규칙 {rule.pk}: {rule.name}] {comment}'.strip())
    for u in cc:
        ApprovalCC.objects.get_or_create(doc=doc, user=u)
    return doc


@transaction.atomic
def add_rule(kind_code, min_amount, max_amount, name, steps):
    """steps: [('TEAM_HEAD', None), ('USER', 대표), ...]. 같은 종류의 금액 구간이 겹치면 거부."""
    from django.db import connection
    with connection.cursor() as cur:   # 두 사람이 동시에 겹치는 규칙을 넣지 못하게
        cur.execute('LOCK TABLE approval_approvalrule IN SHARE ROW EXCLUSIVE MODE')
    hi = max_amount if max_amount is not None else float('inf')
    for r in ApprovalRule.objects.filter(kind=kind_code, is_active=True):
        rhi = r.max_amount if r.max_amount is not None else float('inf')
        if min_amount < rhi and r.min_amount < hi:
            raise BusinessError(f'금액 구간이 기존 규칙 "{r.name}" 과 겹칩니다.')
    rule = ApprovalRule.objects.create(kind=kind_code, min_amount=min_amount, max_amount=max_amount, name=name)
    for n, (who, u) in enumerate(steps, 1):
        rule.steps.create(step=n, who=who, user=u)
    return rule


@transaction.atomic
def replace_approver(doc_id, step, new_user, by):
    """퇴사·휴직한 결재자를 바꾼다. 아직 처리하지 않은 줄만."""
    doc = _lock(doc_id)
    line = doc.lines.get(step=step)
    if line.status != 'WAITING':
        raise BusinessError('이미 처리한 결재 줄은 바꿀 수 없습니다.')
    if not new_user.is_active:
        raise BusinessError('사용 중지된 사람으로 바꿀 수 없습니다.')
    if new_user.pk == doc.drafter_id or doc.lines.exclude(pk=line.pk).filter(
            Q(approver=new_user) | Q(acted_by=new_user)).exists():
        raise BusinessError('작성자이거나 이미 결재선에 있는 사람입니다.')
    before = line.approver_id
    line.approver = new_user
    line.save(update_fields=['approver'])
    ApprovalHistory.objects.create(doc=doc, actor=by, action='REPLACE',
                                   comment=f'{step}단계 결재자 변경({before} → {new_user.pk})')
    return doc
