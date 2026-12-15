from django.contrib import admin

from accounting.services import book_start

from .models import PartnerOpeningBalance


@admin.register(PartnerOpeningBalance)
class OpeningAdmin(admin.ModelAdmin):
    list_display = ('partner', 'kind', 'amount', 'as_of')

    # 2권 11장: 회계를 시작한 뒤에 기초잔액을 고치면 장부(기초잔액 전표)와 어긋난다
    def _open(self):
        return book_start() is None

    def has_add_permission(self, request):
        return self._open() and super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        return self._open() and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return self._open() and super().has_delete_permission(request, obj)
