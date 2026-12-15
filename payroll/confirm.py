"""2권 17장: 급여 확정·지급·정정·명세서 교부."""
from collections import defaultdict

from django.db import transaction
from django.db.models import Sum

from accounting.rules import on_payroll, on_payout
from common.services import BusinessError, audit
from finance.services import ensure_period_open
from hr.models import Employee

from .deduct import compute_all
from .models import Payout, PayrollRun, Payslip
from .services import employees_in, month_range, net, save_lines


def _book_day(run):
    """급여 비용을 적는 날: 정기 급여는 일한 달의 마지막 날, 정정 급여는 정정분 지급일."""
    return month_range(run.yyyymm)[1] if run.kind == 'REGULAR' else run.pay_date


def _people(run):
    return Employee.objects.filter(pk__in=run.lines.values('employee')).order_by('emp_no')


@transaction.atomic
def confirm_payroll(run_id, user):
    run = PayrollRun.objects.select_for_update().get(pk=run_id)
    if run.status != 'DRAFT':
        raise BusinessError('이미 확정한 급여입니다.')
    ensure_period_open(_book_day(run), 'PAYROLL')
    saved = {(l.employee, l.item.code): l.amount for l in run.lines.select_related('employee', 'item')}
    if not saved:
        raise BusinessError('급여 줄이 없습니다. 먼저 계산하세요.')
    # 계산한 뒤 조정·규칙·고정 항목이 바뀌었으면 옛 금액으로 확정하지 않는다
    now = {k: a for k, (a, _) in _target_rows(run).items() if a}
    if now != saved:
        raise BusinessError('계산한 뒤에 바뀐 값이 있습니다. 급여를 다시 계산하고 확인한 다음 확정하세요.')
    people = list(_people(run))
    if run.kind == 'REGULAR':
        for emp in people:
            if net(run, emp) < 0:
                raise BusinessError(f'{emp.name} 의 차인 지급액이 0원보다 작습니다. 공제를 나눠 걷는 등 사람이 정하세요.')
    run.status, run.updated_by = 'CONFIRMED', user
    run.save(update_fields=['status', 'updated_by', 'updated_at'])
    Payslip.objects.bulk_create([Payslip(run=run, employee=e) for e in people])
    on_payroll(run, _book_day(run), user)
    audit(user, 'CONFIRM', run, after={'yyyymm': run.yyyymm, 'kind': run.kind, 'people': len(people)})
    return run


def _target_rows(run):
    if run.kind == 'REGULAR':
        return compute_all(run.yyyymm, run.pay_date)
    return _difference(run.corrects)


def _difference(original):
    """지금 다시 계산한 값 - (원래 급여 + 이미 확정한 정정). 세금도 원래 지급일의 표로 다시 계산한다."""
    paid = defaultdict(int)
    for r in [original, *original.corrections.filter(status='CONFIRMED')]:
        for l in r.lines.select_related('employee', 'item'):
            paid[(l.employee, l.item.code)] += l.amount
    now = compute_all(original.yyyymm, original.pay_date)
    out = {}
    for k in dict.fromkeys([*now, *paid]):
        amt, why = now.get(k, (0, '없어짐'))
        if amt != paid[k]:
            out[k] = (amt - paid[k], f'다시 계산 {amt:,}원 - 이미 반영 {paid[k]:,}원 [{why}]')
    return out


@transaction.atomic
def make_correction(original_id, pay_date, reason, user):
    """확정한 급여는 그대로 두고 차이만 담은 정정 급여를 만든다."""
    o = PayrollRun.objects.select_for_update().get(pk=original_id)
    if o.kind != 'REGULAR' or o.status != 'CONFIRMED':
        raise BusinessError('확정한 정기 급여만 정정합니다.')
    if not reason:
        raise BusinessError('정정하는 이유를 적어 주세요.')
    if o.corrections.filter(status='DRAFT').exists():
        raise BusinessError('확정하지 않은 정정 급여가 이미 있습니다.')
    rows = _difference(o)
    if not rows:
        raise BusinessError('다시 계산해도 차이가 없습니다.')
    run = PayrollRun.objects.create(yyyymm=o.yyyymm, kind='CORRECTION', corrects=o, pay_date=pay_date,
                                    created_by=user, updated_by=user)
    save_lines(run, rows)
    audit(user, 'CORRECT', run, after={'yyyymm': o.yyyymm, 'reason': reason})
    return run


@transaction.atomic
def record_payouts(run_id, paid_date, amounts, user):
    """은행 이체 결과 넣기. amounts: {직원: 실제 보낸 금액}. 급여대장보다 많이 보낸 기록은 거부한다."""
    run = PayrollRun.objects.select_for_update().get(pk=run_id)
    if run.status != 'CONFIRMED':
        raise BusinessError('확정한 급여만 지급합니다.')
    ensure_period_open(paid_date)                       # 돈이 나가는 거래라 업무 마감을 따른다
    for emp, amount in amounts.items():
        done = run.payouts.filter(employee=emp).aggregate(s=Sum('amount'))['s'] or 0
        if amount <= 0 or done + amount > net(run, emp):
            raise BusinessError(f'{emp.name}: 지급액 {amount:,}원이 남은 지급액 {net(run, emp) - done:,}원과 맞지 않습니다.')
        p = Payout.objects.create(run=run, employee=emp, amount=amount, paid_date=paid_date)
        on_payout(p, user)
    audit(user, 'PAYOUT', run, after={'people': len(amounts), 'total': sum(amounts.values())})


def payout_diff(run):
    """급여대장 ↔ 지급액 대사: [(직원, 차인 지급액, 실제 지급액)] 다른 사람만."""
    paid = dict(run.payouts.values_list('employee').annotate(s=Sum('amount')))
    return [(e, net(run, e), paid.get(e.pk, 0)) for e in _people(run) if net(run, e) != paid.get(e.pk, 0)]


def check_before_close(yyyymm):
    """급여 마감 전: 그달 재직자가 있으면 정기 급여가 확정돼 있어야 하고, 쓰다 만 정정이 없어야 한다."""
    if employees_in(yyyymm) and not PayrollRun.objects.filter(yyyymm=yyyymm, kind='REGULAR',
                                                              status='CONFIRMED').exists():
        raise BusinessError('이달 급여를 확정한 뒤에 급여 마감을 하세요.')
    if PayrollRun.objects.filter(yyyymm=yyyymm, status='DRAFT').exists():
        raise BusinessError('확정하지 않은 급여가 있습니다.')


def payslip_data(slip):
    """임금명세서에 적을 것(근로기준법 시행령 제27조의2): 사람, 지급일, 총액, 구성 항목별 금액과 계산 방법, 공제 내역."""
    from hr.attendance import month_summary
    lines = list(slip.run.lines.filter(employee=slip.employee).select_related('item').order_by('item__sort'))
    earn = [l for l in lines if l.item.kind == 'EARN']
    deduct = [l for l in lines if l.item.kind == 'DEDUCT']
    s = month_summary(slip.employee, slip.run.yyyymm)
    return dict(slip=slip, run=slip.run, employee=slip.employee, earn=earn, deduct=deduct,
                gross=sum(l.amount for l in earn), deducted=sum(l.amount for l in deduct),
                net=net(slip.run, slip.employee),
                hours=[(n, s[k] / 60) for k, n in [('overtime', '연장'), ('night', '야간'), ('holiday', '휴일(8시간까지)'),
                                                   ('holiday_over8', '휴일(8시간 넘음)')] if s[k]])
