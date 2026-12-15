from django.apps import AppConfig


class ApprovalConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'approval'

    def ready(self):
        from .kinds import register_all
        register_all()
