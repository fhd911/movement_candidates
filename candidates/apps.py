from django.apps import AppConfig


class CandidatesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "candidates"
    verbose_name = "حركة المرشحين للإدارة المدرسية"

    def ready(self):
        """
        يتم استيراد الإشعارات (signals) عند جاهزية التطبيق،
        حتى يتم تشغيل محرك المطابقة قبل حفظ المرشح، أو أي
        منطق آخر مضاف في candidates/signals.py
        """
        from . import signals  # noqa: F401
