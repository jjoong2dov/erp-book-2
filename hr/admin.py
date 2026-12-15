from django.contrib import admin

from .models import Employee, Holiday, WorkSchedule

admin.site.register(WorkSchedule)
admin.site.register(Holiday)


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ('emp_no', 'name', 'hire_date', 'retire_date')
    search_fields = ('emp_no', 'name')
