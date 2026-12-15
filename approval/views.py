from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from common.services import BusinessError

from . import services as ap
from .models import ApprovalDoc, Attachment
from .registry import kind_of


def _visible(user):
    """결재 문서는 올린 사람, 결재선에 있는 사람, 참조자만 본다(2권 7장: 대결 중이거나 대결로 처리한 사람도)."""
    if user.is_superuser:
        return ApprovalDoc.objects.all()
    return ApprovalDoc.objects.filter(
        Q(drafter=user) | Q(lines__approver=user) | Q(lines__acted_by=user) | Q(ccs__user=user) |
        Q(status='IN_PROGRESS', lines__status='WAITING', lines__approver__in=ap.owners_for(user))).distinct()


@login_required
def inbox(request):
    sent = ApprovalDoc.objects.filter(drafter=request.user).order_by('-id')[:50]
    mine = Q(lines__approver=request.user) | Q(lines__acted_by=request.user)
    done = _visible(request.user).filter(mine & ~Q(lines__status='WAITING')).distinct().order_by('-id')[:50]
    cc = ApprovalDoc.objects.filter(ccs__user=request.user).order_by('-id')[:50]
    return render(request, 'erp/approval_inbox.html',
                  dict(todo=ap.inbox(request.user), sent=sent, done=done, cc=cc))


def _facts(doc):
    k = kind_of(doc.kind)
    return k.facts(k.get(ap.target_id(doc)))


@login_required
def detail(request, pk):
    doc = get_object_or_404(_visible(request.user), pk=pk)
    my_turn = (doc.status == 'IN_PROGRESS' and doc.drafter_id != request.user.pk and
               doc.lines.filter(step=doc.current_step, approver__in=[request.user.pk, *ap.owners_for(request.user)]).exists())
    return render(request, 'erp/approval_detail.html', dict(
        doc=doc, po=doc.order, facts=_facts(doc), lines=doc.lines.select_related('approver', 'acted_by'),
        history=doc.history.select_related('actor').order_by('id'), my_turn=my_turn,
        can_attach=_can_attach(doc, request.user)))


@login_required
def act(request, pk, action):
    if request.method != 'POST':
        raise PermissionDenied
    doc = get_object_or_404(_visible(request.user), pk=pk)
    c = request.POST.get('comment', '')
    try:
        if action == 'approve':
            ap.approve(doc.pk, request.user, c)
            messages.success(request, '승인했습니다.')
        elif action == 'reject':
            ap.reject(doc.pk, request.user, c)
            messages.success(request, '반려했습니다.')
        elif action == 'recall':
            ap.recall(doc.pk, request.user)
            messages.success(request, '회수했습니다.')
    except BusinessError as e:
        messages.error(request, str(e))
    return redirect('approval_detail', pk)


ALLOWED_EXT = {'.pdf', '.png', '.jpg', '.jpeg', '.xlsx', '.docx', '.hwp', '.hwpx', '.txt', '.zip'}
MAX_SIZE = 10 * 1024 * 1024  # 10MB


def _can_attach(doc, user):
    """첨부는 결재가 끝나기 전까지, 올린 사람과 결재선에 있는 사람만. 참조자는 보기만 한다."""
    return doc.status == 'IN_PROGRESS' and (
        doc.drafter_id == user.pk or doc.lines.filter(approver__in=[user.pk, *ap.owners_for(user)]).exists())


@login_required
@transaction.atomic
def attach_upload(request, pk):
    get_object_or_404(_visible(request.user), pk=pk)
    doc = ApprovalDoc.objects.select_for_update().get(pk=pk)      # 마지막 승인과 겹치면 끝난 뒤의 상태를 본다
    if not _can_attach(doc, request.user):
        raise PermissionDenied
    f = request.FILES.get('file')
    if request.method == 'POST' and f:
        import os
        ext = os.path.splitext(f.name)[1].lower()
        if ext not in ALLOWED_EXT:
            messages.error(request, f'올릴 수 없는 파일 형식입니다: {ext}')
        elif f.size > MAX_SIZE:
            messages.error(request, '10MB 보다 큰 파일은 올릴 수 없습니다.')
        else:
            Attachment.objects.create(doc=doc, file=f, original_name=f.name[:200], size=f.size,
                                      uploader=request.user)
            messages.success(request, '첨부했습니다.')
    return redirect('approval_detail', pk)


@login_required
def attach_download(request, pk):
    """첨부는 웹 서버가 직접 내주지 않는다. 결재 문서를 볼 수 있는 사람인지 확인한 뒤 내준다."""
    a = get_object_or_404(Attachment, pk=pk)
    get_object_or_404(_visible(request.user), pk=a.doc_id)
    from django.http import FileResponse
    return FileResponse(a.file.open('rb'), as_attachment=True, filename=a.original_name)
