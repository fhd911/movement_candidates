from django.contrib import admin

from .models import (
    MovementCycle,
    Candidate,
    Committee,
    ScreeningResult,
    ExamResult,
    Interview,
    CandidateLog,
)


# -----------------------------
# حركة الإدارة المدرسية
# -----------------------------
@admin.register(MovementCycle)
class MovementCycleAdmin(admin.ModelAdmin):
    list_display = ("name", "year", "is_active", "start_date", "end_date")
    list_filter = ("is_active", "year")
    search_fields = ("name", "year")
    ordering = ("-year",)


# -----------------------------
# بيانات المترشحين
# -----------------------------
@admin.register(Candidate)
class CandidateAdmin(admin.ModelAdmin):
    """
    لوحة المرشحين في الأدمن:
    - تعرض أهم الحقول الأساسية
    - تُظهر معلومات المطابقة والخدمة واعتماد البيانات
    """

    list_display = (
        "full_name",
        "national_id",
        "office",
        "current_school",
        "requested_school",
        "cycle",
        "stage",
        "status",
        "years_of_service",
        "sector_match_display",
        "under_min_service_display",
        "rules_ok_display",
        "data_verified",
    )
    list_filter = (
        "cycle",
        "office",
        "stage",
        "status",
        "gender",
        "rules_ok",
        "under_min_service",
        "sector_match",
        "data_quality_status",
        "data_verified",
    )
    search_fields = (
        "full_name",
        "national_id",
        "employee_id",
        "current_school",
        "requested_school",
        "noor_school",
    )
    list_per_page = 50
    date_hierarchy = "created_at"
    list_select_related = ("cycle", "data_verified_by")

    # نجعل الحقول المحسوبة للقراءة فقط (تُحدّث من محرك المطابقة)
    readonly_fields = (
        "created_at",
        "updated_at",
        "years_of_service",
        "under_min_service",
        "sector_match",
        "data_quality_status",
        "rules_ok",
    )

    fieldsets = (
        (
            "البيانات الأساسية",
            {
                "fields": (
                    "cycle",
                    "full_name",
                    "national_id",
                    "employee_id",
                    "gender",
                    ("mobile", "email"),
                )
            },
        ),
        (
            "البيانات الوظيفية والمدرسية",
            {
                "fields": (
                    "current_job",
                    "current_school",
                    ("office", "governorate"),
                )
            },
        ),
        (
            "الترشح والمدرسة المطلوبة",
            {
                "fields": (
                    "formations_nomination",
                    "requested_school",
                    "cv_link",
                )
            },
        ),
        (
            "بيانات نور (خام)",
            {
                "classes": ("collapse",),
                "fields": (
                    "noor_current_job",
                    "noor_sector",
                    "noor_rank",
                    "noor_start_date",
                    "noor_school",
                ),
            },
        ),
        (
            "حقلّات التطبيع والحساب (للمطابقة)",
            {
                "classes": ("collapse",),
                "fields": (
                    "noor_sector_norm",
                    "requested_sector_norm",
                    "hire_date",
                    "years_of_service",
                    "under_min_service",
                    "sector_match",
                    "data_quality_status",
                ),
            },
        ),
        (
            "المرحلة والحالة في الحركة",
            {
                "fields": (
                    "stage",
                    "status",
                    "rules_ok",
                    "rules_fail_reason",
                    "years_experience",
                )
            },
        ),
        (
            "اعتماد بيانات المطابقة",
            {
                "fields": (
                    "data_verified",
                    "data_verified_at",
                    "data_verified_by",
                )
            },
        ),
        (
            "الوقت",
            {
                "classes": ("collapse",),
                "fields": ("created_at", "updated_at"),
            },
        ),
    )

    # --------- أعمدة عرض مخصّصة للحقلّات المنطقية --------- #

    @admin.display(
        description="مطابقة القطاع",
        ordering="sector_match",
    )
    def sector_match_display(self, obj: Candidate) -> str:
        if obj.sector_match is True:
            return "✅ مطابق"
        elif obj.sector_match is False:
            return "❌ غير مطابق"
        return "— غير محدد"

    @admin.display(
        description="الخدمة أقل من الحد الأدنى؟",
        ordering="under_min_service",
    )
    def under_min_service_display(self, obj: Candidate) -> str:
        if obj.under_min_service is True:
            return "⚠ أقل من الحد"
        elif obj.under_min_service is False:
            return "✓ ضمن الحد"
        return "— غير محسوب"

    @admin.display(
        description="انطباق الضوابط",
        ordering="rules_ok",
    )
    def rules_ok_display(self, obj: Candidate) -> str:
        if obj.rules_ok is True:
            return "✅ تنطبق"
        elif obj.rules_ok is False:
            return "❌ لا تنطبق"
        return "— غير محسوم"


# -----------------------------
# اللجان
# -----------------------------
@admin.register(Committee)
class CommitteeAdmin(admin.ModelAdmin):
    list_display = ("name", "type", "office", "members_list")
    list_filter = ("type", "office")
    search_fields = ("name", "office")
    # لسهولة اختيار الأعضاء (ManyToMany)
    filter_horizontal = ("members",)

    def members_list(self, obj):
        """
        إظهار الأعضاء في جدول الأدمن كسلسلة نصية.
        """
        members = obj.members.all()
        if not members:
            return "لا يوجد أعضاء"
        return "، ".join([m.get_full_name() or m.username for m in members])

    members_list.short_description = "أعضاء اللجنة"


# -----------------------------
# نتائج المطابقة
# -----------------------------
@admin.register(ScreeningResult)
class ScreeningResultAdmin(admin.ModelAdmin):
    list_display = (
        "candidate",
        "is_eligible_for_exam",
        "total_score",
        "committee",
        "done_by",
        "created_at",
    )
    list_filter = ("is_eligible_for_exam", "committee")
    search_fields = ("candidate__full_name", "candidate__national_id")
    readonly_fields = ("created_at", "updated_at")


# -----------------------------
# نتائج الاختبار
# -----------------------------
@admin.register(ExamResult)
class ExamResultAdmin(admin.ModelAdmin):
    list_display = ("candidate", "score", "is_passed", "exam_date", "committee")
    list_filter = ("is_passed", "exam_date", "committee")
    search_fields = ("candidate__full_name", "candidate__national_id")
    readonly_fields = ("created_at", "updated_at")


# -----------------------------
# المقابلات
# -----------------------------
@admin.register(Interview)
class InterviewAdmin(admin.ModelAdmin):
    list_display = ("candidate", "total_score", "is_recommended", "date", "committee")
    list_filter = ("is_recommended", "date", "committee")
    search_fields = ("candidate__full_name", "candidate__national_id")
    readonly_fields = ("created_at", "updated_at")


# -----------------------------
# سجل حركة المترشحين
# -----------------------------
@admin.register(CandidateLog)
class CandidateLogAdmin(admin.ModelAdmin):
    list_display = (
        "candidate",
        "action",
        "old_stage",
        "new_stage",
        "old_status",
        "new_status",
        "user",
        "timestamp",
    )
    list_filter = ("action", "old_stage", "new_stage", "old_status", "new_status")
    search_fields = ("candidate__full_name", "candidate__national_id", "action")
    readonly_fields = ("timestamp",)
    date_hierarchy = "timestamp"
