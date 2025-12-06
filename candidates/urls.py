from django.urls import path
from . import views

app_name = "candidates"

urlpatterns = [
    # الصفحة الرئيسية الذكية
    path("home/", views.home, name="home"),

    # شاشة خاصة بأعضاء لجان المطابقة
    path(
        "my-screening/",
        views.my_screening_candidates,
        name="my_screening_candidates",
    ),

    # لوحة الإحصاءات المتقدمة للحركة
    path(
        "stats/",
        views.movement_stats,
        name="movement_stats",
    ),

    # ✅ تصدير إحصاءات الحركة إلى CSV
    path(
        "stats/export/",
        views.movement_stats_export,
        name="movement_stats_export",
    ),

    # شاشة ترتيب المرشحين لكل مدرسة
    path(
        "schools/ranking/",
        views.school_ranking,
        name="school_ranking",
    ),

    # شاشة مخصّصة للجان – متابعة المدارس والمرشحين عليها
    path(
        "committees/",
        views.committee_dashboard,
        name="committee_dashboard",
    ),

    # شاشة توزيع المرشحين على اللجان
    path(
        "committees/assignment/",
        views.committee_assignment,
        name="committee_assignment",
    ),

    # زر التوزيع الآلي على اللجان
    path(
        "committees/auto-assign/",
        views.auto_assign_committees,
        name="auto_assign_committees",
    ),

    # ✅ زر إلغاء التوزيع الآلي (إزالة اللجان عن المرشحين في النتائج الحالية)
    path(
        "committees/auto-unassign/",
        views.auto_unassign_committees,
        name="auto_unassign_committees",
    ),

    # حفظ تحويل مرشح واحد إلى لجنة
    path(
        "committees/assign/<int:pk>/",
        views.assign_candidate_to_committee,
        name="assign_candidate_to_committee",
    ),

    # لوحة أكثر المدارس طلباً
    path(
        "top-schools/",
        views.top_schools,
        name="top_schools",
    ),

    # تصدير المرشحين المعتمدين لملف CSV
    path(
        "export/verified/",
        views.export_verified_excel,
        name="export_verified_excel",
    ),

    # دليل المرشحين (قائمة المرشحين)
    path(
        "",
        views.candidate_list,
        name="list",
    ),

    # صفحة بيانات مرشح واحد
    path(
        "<int:pk>/",
        views.candidate_detail,
        name="detail",
    ),

    # تقرير مطبوع لمطابقة بيانات المرشح
    path(
        "<int:pk>/screening-report/",
        views.candidate_screening_report,
        name="candidate_screening_report",
    ),

    # تغيير حالة انطباق الضوابط
    path(
        "<int:pk>/rules/",
        views.update_rules,          # أو views.toggle_rules_status لو حاب تستخدم alias
        name="toggle_rules_status",
    ),

    # تبديل حالة اعتماد البيانات
    path(
        "<int:pk>/verify/",
        views.toggle_data_verified,
        name="toggle_data_verified",
    ),
]
