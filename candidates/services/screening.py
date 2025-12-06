# candidates/services/screening.py
from datetime import date
from django.conf import settings

from candidates.models import Candidate

MIN_SERVICE_YEARS = getattr(settings, "MIN_SERVICE_YEARS", 8)


class CandidateScreeningEngine:
    """
    محرك يقوم بحساب:
    - مطابقة القطاع
    - سنوات الخدمة وأقل من الحد الأدنى
    - جودة البيانات
    - انطباق الضوابط النهائية
    """

    def __init__(self, candidate: Candidate):
        self.c = candidate

    def run(self) -> Candidate:
        """يشغّل كل الفحوصات ويرجع الكائن بعد التعديل (بدون حفظ)."""
        self._check_sector()
        self._check_service_years()
        self._check_data_quality()
        self._compute_rules_ok()
        return self.c

    # ------------- الفحوصات الداخلية ------------- #
    def _check_sector(self) -> None:
        """
        مقارنة القطاع المطلوب مع قطاع نور بعد التطبيع:
        requested_sector_norm vs noor_sector_norm
        """
        if self.c.requested_sector_norm and self.c.noor_sector_norm:
            self.c.sector_match = (
                self.c.requested_sector_norm.strip()
                == self.c.noor_sector_norm.strip()
            )
        else:
            # لا توجد بيانات كافية للمقارنة
            self.c.sector_match = None

    def _check_service_years(self) -> None:
        """
        حساب سنوات الخدمة من hire_date إن وجد،
        وتحديد هل هي أقل من الحد الأدنى أم لا.
        """
        if self.c.hire_date:
            diff_days = (date.today() - self.c.hire_date).days
            years = diff_days // 365
            self.c.years_of_service = years
            self.c.under_min_service = years < MIN_SERVICE_YEARS
        else:
            self.c.years_of_service = None
            self.c.under_min_service = None

    def _check_data_quality(self) -> None:
        """
        التحقق من اكتمال بعض الحقول الأساسية:
        - national_id
        - current_school
        - requested_school
        """
        missing = []

        for field in ["national_id", "current_school", "requested_school"]:
            value = (getattr(self.c, field) or "").strip()
            if not value:
                missing.append(field)

        if missing:
            self.c.data_quality_status = "missing"
        else:
            self.c.data_quality_status = "ok"

    def _compute_rules_ok(self) -> None:
        """
        منطق انطباق الضوابط (تقدر تعدّله لاحقاً بسهولة):

        ✅ تنطبق الضوابط إذا:
        - القطاع مطابق
        - سنوات الخدمة ليست أقل من الحد الأدنى
        - جودة البيانات ok
        """
        if (
            self.c.sector_match is True
            and self.c.under_min_service is False
            and self.c.data_quality_status == "ok"
        ):
            self.c.rules_ok = True
        elif (
            self.c.sector_match is None
            or self.c.under_min_service is None
            or self.c.data_quality_status is None
        ):
            self.c.rules_ok = None  # غير محسومة
        else:
            self.c.rules_ok = False
