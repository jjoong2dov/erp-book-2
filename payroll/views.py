"""2권 17장: 임금명세서 화면. 급여는 부서장에게도 보이지 않는다: 본인 또는 급여 담당 권한만."""
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from .confirm import payslip_data
from .models import Payslip


def visible(user):
    """볼 수 있는 명세서. 데이터 범위(내 부서)를 쓰지 않는다."""
    if user.has_perm('payroll.view_payrollrun'):
        return Payslip.objects.all()
    return Payslip.objects.filter(employee__user=user)


@login_required
def payslip_list(request):
    rows = visible(request.user).select_related('run', 'employee').order_by('-run__yyyymm', 'employee__emp_no')[:200]
    return render(request, 'erp/payslip_list.html', dict(rows=rows))


@login_required
def payslip(request, pk):
    slip = get_object_or_404(visible(request.user).select_related('run', 'employee'), pk=pk)   # 남의 것은 404
    if slip.first_viewed_at is None and slip.employee.user_id == request.user.pk:
        Payslip.objects.filter(pk=slip.pk, first_viewed_at=None).update(first_viewed_at=timezone.now())
    return render(request, 'erp/payslip.html', payslip_data(slip))
