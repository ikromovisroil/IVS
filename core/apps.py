from django.apps import AppConfig

class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core"

    def ready(self):
        import core.login_guard  # noqa: F401 — signal
        import core.signals.audit_signals
        import core.signals.auth_audit
        import core.signals.notification_signals
