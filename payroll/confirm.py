"""2권 17장: 급여 확정·지급·정정·명세서 교부."""
import hashlib
from collections import defaultdict
from datetime import timedelta

from django.db import transaction
from django.db.models import Sum

from accounting.rules import on_payroll, on_payout
from accounting.services import book_start
from common.services import BusinessError, audit
from finance.models import PeriodClose
from finance.services import ensure_period_open
from hr.models import Employee

from .deduct import compute_all
from .models import PayLine, Payout, PayrollRun, Payslip
from .services import employees_in, month_range, net, save_lines


def _book_day(run):
    """급여 비용을 적는 날: 정기 급여는 일한 달의 마지막 날, 정정 급여는 정정분 지급일."""
    return month_range(run.yyyymm)[1] if run.kind == 'REGULAR' else run.pay_date


def _people(run):
    return Employee.objects.filter(pk__in=run.lines.values('employee')).order_by('emp_no')


def _attend_closed(yyyymm):
    if not PeriodClose.objects.filter(kind='ATTEND', yyyymm=yyyymm).exists():
        raise BusinessError('근태 마감이 풀려 있습니다. 근태를 다시 마감한 뒤 하세요.')


def stamp(run):
    """급여 줄을 짧은 글자로 줄인 값. 화면에서 본 급여와 확정하는 급여가 같은지 견줄 때 쓴다."""
    rows = run.lines.order_by('employee', 'item').values_list('employee', 'item', 'amount')
    return hashlib.sha256(repr((str(run.pay_date), list(rows))).encode()).hexdigest()[:16]


@transaction.atomic
def confirm_payroll(run_id, user, seen=None):
    """seen: 확정 단추가 있던 화면의 stamp. 그 뒤에 다른 사람이 다시 계산했으면 거부한다."""
    run = PayrollRun.objects.select_for_update().get(pk=run_id)
    if run.status != 'DRAFT':
        raise BusinessError('이미 확정한 급여입니다.')
    if seen is not None and seen != stamp(run):
        raise BusinessError('화면을 연 뒤에 급여가 다시 계산되었습니다. 바뀐 금액을 확인한 다음 확정하세요.')
    start = book_start()
    if start and _book_day(run) < start:
        raise BusinessError(f'장부 시작일({start}) 앞 달의 급여라 장부에 적히지 않습니다. 회계를 시작하기 전에 확정했어야 합니다.')
    ensure_period_open(_book_day(run), 'PAYROLL')
    _attend_closed(run.yyyymm)              # 계산한 뒤 근태 마감을 풀었다면 근태가 바뀌는 중일 수 있다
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
    Payslip.objects.bulk_create([Payslip(run=run, employee=e, hours=_hours(e, run.yyyymm)) for e in people])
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
    if pay_date < o.pay_date:
        raise BusinessError('정정분 지급일은 원래 지급일보다 앞설 수 없습니다.')
    _attend_closed(o.yyyymm)
    ensure_period_open(pay_date, 'PAYROLL')             # 마감한 달이면 만들지도 않는다(마감과 같은 잠금으로 줄을 선다)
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


def _family(run):
    """원래 급여와 확정한 정정을 한 묶음으로. 줄 돈과 준 돈은 늘 이 묶음으로 견준다."""
    root = run.corrects or run
    return [r for r in [root, *root.corrections.order_by('pk')] if r.status == 'CONFIRMED']


def _due_paid(runs, emp):
    paid = Payout.objects.filter(run__in=runs, employee=emp).aggregate(s=Sum('amount'))['s'] or 0
    return sum(net(r, emp) for r in runs), paid


@transaction.atomic
def record_payouts(run_id, paid_date, amounts, user):
    """은행 이체 결과 넣기. amounts: {직원: 금액}. 보낸 돈은 양수, 돌려받은 돈은 음수.
    원래 급여와 정정을 합친 '남은 금액'을 넘거나 방향이 반대인 기록은 거부한다."""
    run = PayrollRun.objects.get(pk=run_id)
    PayrollRun.objects.select_for_update().get(pk=run.corrects_id or run.pk)    # 묶음의 첫 급여로 줄을 세운다
    if run.status != 'CONFIRMED':
        raise BusinessError('확정한 급여만 지급합니다.')
    start = book_start()
    if start and paid_date < start:
        raise BusinessError(f'이체일이 장부 시작일({start})보다 앞입니다. 날짜를 확인하세요.')
    ensure_period_open(paid_date)                       # 돈이 움직이는 거래라 업무 마감을 따른다
    runs = _family(run)
    for emp, amount in amounts.items():
        due, paid = _due_paid(runs, emp)
        left = due - paid
        if not (0 < amount <= left or left <= amount < 0):
            raise BusinessError(f'{emp.name}: {amount:,}원은 남은 지급액 {left:,}원과 맞지 않습니다'
                                + ('(돌려받을 금액은 음수로 적습니다).' if left < 0 else '.'))
        on_payout(Payout.objects.create(run=run, employee=emp, amount=amount, paid_date=paid_date), user)
    audit(user, 'PAYOUT', run, after={'people': len(amounts), 'total': sum(amounts.values())})


def payout_diff(run):
    """급여대장 ↔ 지급액 대사: [(직원, 줄 돈, 준 돈)] 다른 사람만. 정정까지 합쳐서 본다."""
    runs = _family(run)
    people = Employee.objects.filter(pk__in=PayLine.objects.filter(run__in=runs).values('employee')).order_by('emp_no')
    return [(e, *dp) for e in people for dp in [_due_paid(runs, e)] if dp[0] != dp[1]]


def unpaid_before(day):
    """day 전 장부에 적힐 급여 중 아직 안 준 금액. 그런 급여가 하나도 없으면 None(회계 전환에서 쓴다)."""
    runs = [r for r in PayrollRun.objects.filter(status='CONFIRMED') if _book_day(r) < day]
    if not runs:
        return None
    due = sum(net(r, e) for r in runs for e in _people(r))
    return due - (Payout.objects.filter(run__in=runs).aggregate(s=Sum('amount'))['s'] or 0)


def check_before_books(start):
    """회계 전환 전: 급여를 이 ERP 로 하고 있다면, 시작일 앞 달까지는 확정돼 있고 시작일부터의 것은 아직 없어야 한다.
    어느 쪽이든 어기면 그 급여는 기초잔액에도 분개에도 들어가지 않는다."""
    runs = list(PayrollRun.objects.all())
    if not runs:
        return
    if any(r.status == 'CONFIRMED' and _book_day(r) >= start for r in runs) or Payout.objects.filter(paid_date__gte=start).exists():
        raise BusinessError('장부 시작일부터의 급여 확정이나 이체 기록이 이미 있습니다. 시작일을 다음 달로 잡으세요.')
    if any(r.status == 'DRAFT' and _book_day(r) < start for r in runs):
        raise BusinessError('장부 시작일 앞의 급여 가운데 확정하지 않은 것이 있습니다. 먼저 확정하세요.')
    before = f'{start - timedelta(1):%Y%m}'
    if employees_in(before) and not any(r.yyyymm == before and r.kind == 'REGULAR' for r in runs):
        raise BusinessError(f'{before[:4]}-{before[4:]} 급여가 없습니다. 그달 급여를 확정한 뒤 회계를 시작하세요.')


@transaction.atomic
def drop_correction(run_id, user):
    """확정하지 않은 정정 급여를 버린다(지급일을 바꾸려면 버리고 다시 만든다)."""
    run = PayrollRun.objects.select_for_update().get(pk=run_id)
    if run.kind != 'CORRECTION' or run.status != 'DRAFT':
        raise BusinessError('확정하지 않은 정정 급여만 버릴 수 있습니다.')
    audit(user, 'DELETE', run, before={'yyyymm': run.yyyymm, 'lines': run.lines.count()})
    run.delete()


def check_before_close(yyyymm):
    """급여 마감 전: 그달 재직자가 있으면 정기 급여가 확정돼 있어야 하고, 이달까지 장부에 적힐 급여가 작성 중이면 안 된다."""
    if employees_in(yyyymm) and not PayrollRun.objects.filter(yyyymm=yyyymm, kind='REGULAR',
                                                              status='CONFIRMED').exists():
        raise BusinessError('이달 급여를 확정한 뒤에 급여 마감을 하세요.')
    # 정정 급여는 일한 달(yyyymm)이 아니라 정정분 지급일이 속한 달의 장부에 적힌다
    last = month_range(yyyymm)[1]
    if any(_book_day(r) <= last for r in PayrollRun.objects.filter(status='DRAFT')):
        raise BusinessError('확정하지 않은 급여가 있습니다.')


def _hours(emp, yyyymm):
    """명세서에 적을 연장·야간·휴일 시간. 확정할 때 박아 둔다: 나중에 근태를 고쳐 정정해도 이미 준 명세서는 그대로여야 한다."""
    from hr.attendance import month_summary
    s = month_summary(emp, yyyymm)
    return [[n, s[k] / 60] for k, n in [('overtime', '연장'), ('night', '야간'), ('holiday', '휴일(8시간까지)'),
                                        ('holiday_over8', '휴일(8시간 넘음)')] if s[k]]


def payslip_data(slip):
    """임금명세서에 적을 것(근로기준법 시행령 제27조의2): 사람, 지급일, 총액, 구성 항목별 금액과 계산 방법, 공제 내역."""
    lines = list(slip.run.lines.filter(employee=slip.employee).select_related('item').order_by('item__sort'))
    earn = [l for l in lines if l.item.kind == 'EARN']
    deduct = [l for l in lines if l.item.kind == 'DEDUCT']
    return dict(slip=slip, run=slip.run, employee=slip.employee, earn=earn, deduct=deduct,
                gross=sum(l.amount for l in earn), deducted=sum(l.amount for l in deduct),
                net=net(slip.run, slip.employee),
                hours=slip.hours)
