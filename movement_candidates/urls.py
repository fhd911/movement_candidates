# movement_candidates/urls.py

from django.contrib import admin
from django.urls import path, include
from django.contrib.auth.views import LoginView, LogoutView as DjangoLogoutView


class LogoutView(DjangoLogoutView):
    """
    عرض مخصص لتسجيل الخروج:
    - يسمح بـ GET و POST (لأن زر الخروج عندنا رابط عادي).
    - يعتمد على إعداد LOGOUT_REDIRECT_URL في settings للرجوع بعد الخروج.
    """
    # السماح بطلبات GET و POST
    http_method_names = ["get", "post", "options", "head"]

    def get(self, request, *args, **kwargs):
        # نعيد استخدام منطق post حتى يكون السلوك موحّد
        return self.post(request, *args, **kwargs)


urlpatterns = [
    # لوحة تحكم Django الافتراضية
    path("admin/", admin.site.urls),

    # تسجيل الدخول  /accounts/login/
    path(
        "accounts/login/",
        LoginView.as_view(
            template_name="accounts/login.html",
            redirect_authenticated_user=True,  # إن كان مسجلاً الدخول يذهب مباشرة للمنصة
        ),
        name="login",
    ),

    # تسجيل الخروج  /accounts/logout/
    # يقبل GET (من رابط النافبار) و POST
    path(
        "accounts/logout/",
        LogoutView.as_view(),
        name="logout",
    ),

    # مسارات تطبيق المرشحين (المنصة) مع namespace = "candidates"
    # وبالتالي نستخدم في القوالب:
    #   {% url 'candidates:list' %}
    #   {% url 'candidates:candidate_screening_report' candidate.pk %}
    path(
        "",
        include(("candidates.urls", "candidates"), namespace="candidates"),
    ),
]
