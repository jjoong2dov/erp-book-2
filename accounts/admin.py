from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import DataScope, Department, User


@admin.register(User)
class ErpUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (('회사 정보', {'fields': ('employee_no', 'department', 'position_code', 'retired_at')}),)
    list_display = ('username', 'last_name', 'first_name', 'department', 'is_active')
    list_filter = ('department', 'is_active', 'groups')
    actions = ['retire_today']

    @admin.action(description='퇴사 처리(오늘)')
    def retire_today(self, request, queryset):
        import datetime as dt
        from common.services import BusinessError
        from .services import retire
        for u in queryset:
            try:
                emp = getattr(u, 'employee', None)           # 2권 5장: 직원 기록(급여 대상)도 함께 끝낸다
                if emp is not None and (emp.retire_date is None or emp.retire_date > dt.date.today()):
                    from hr.services import retire_employee
                    waiting = retire_employee(emp, dt.date.today(), request.user)
                else:
                    waiting = retire(u, dt.date.today(), request.user)
            except BusinessError as e:
                self.message_user(request, f'{u.username}: {e}', level='error')
                continue
            msg = f'{u.username} 퇴사 처리.'
            if waiting:
                msg += ' 이 사람 차례에서 멈춘 결재: ' + ', '.join(d.title for d in waiting) + ' — 아무도 승인하지 않았으면 회수해 다시 올리고, 승인이 시작됐으면 결재자를 바꾸세요(2권 7장).'
            self.message_user(request, msg)


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    """위 부서는 여기서 바꾸지 않는다. 순환 검사를 거치는 부서 화면(/depts/)에서 바꾼다(2권 4장)."""
    list_display = ('code', 'name', 'parent', 'is_active')
    readonly_fields = ('parent',)


admin.site.register(DataScope)
