"""
Django settings for movement_candidates project.

تم التعديل ليدعم التشغيل محليًا (sqlite) والتشغيل على Render
(PostgreSQL + متغيرات بيئة).
"""

from pathlib import Path
import os

import dj_database_url  # تأكد أنها موجودة في requirements.txt

# ================== المسارات الأساسية ==================

BASE_DIR = Path(__file__).resolve().parent.parent


# ================== الأمن وبيئة التشغيل ==================

# في التطوير يمكن استخدام قيمة افتراضية،
# في الإنتاج (Render) يتم تمرير SECRET_KEY من Environment
SECRET_KEY = os.getenv(
    "SECRET_KEY",
    "dev-secret-key-change-me",  # غيّرها لو حاب محلياً
)

# DEBUG تُقرأ من المتغير، افتراضيًا True محليًا
DEBUG = os.getenv("DEBUG", "True") == "True"

# قائمة الهوستات المسموح بها
# في Render أضف في Environment شيئاً مثل:
# ALLOWED_HOSTS=movement-candidates.onrender.com,127.0.0.1,localhost
ALLOWED_HOSTS: list[str] = os.getenv(
    "ALLOWED_HOSTS",
    "127.0.0.1,localhost",
).split(",")

# يمكن لاحقاً إضافة:
# CSRF_TRUSTED_ORIGINS = os.getenv(
#     "CSRF_TRUSTED_ORIGINS",
#     "https://movement-candidates.onrender.com",
# ).split(",")


# ================== التطبيقات ==================

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    # تطبيق حركة المترشحين (باستخدام AppConfig حتى يعمل ready() والـ signals)
    "candidates.apps.CandidatesConfig",
]


# ================== الوسطاء (Middleware) ==================

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]


ROOT_URLCONF = "movement_candidates.urls"


# ================== القوالب (Templates) ==================

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # مجلد قوالب عام على مستوى المشروع (لـ accounts/login.html مثلاً)
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,  # تفعيل القوالب داخل التطبيقات (candidates/templates/...)
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]


WSGI_APPLICATION = "movement_candidates.wsgi.application"


# ================== قاعدة البيانات ==================
# محليًا: sqlite
# على Render: تُستخدم DATABASE_URL (Postgres)

DATABASES = {
    "default": dj_database_url.config(
        default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
        conn_max_age=600,  # مفيدة للاتصال المستمر مع Postgres في Render
    )
}


# ================== التحقق من كلمات المرور ==================

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]


# ================== الإعدادات اللغوية والزمنية ==================

LANGUAGE_CODE = "ar"          # اللغة العربية
TIME_ZONE = "Asia/Riyadh"     # توقيت الرياض

USE_I18N = True
USE_TZ = True


# ================== الملفات الثابتة (Static) ==================

# مسار الوصول في المتصفح
STATIC_URL = "/static/"

# مجلدات الملفات الثابتة داخل المشروع (إن وجدت)
# يمكنك إنشاء مجلد BASE_DIR / "static" ووضع css/js فيه
STATICFILES_DIRS = [
    BASE_DIR / "static",
]

# مجلد التجميع النهائي للملفات الثابتة في الإنتاج (collectstatic)
STATIC_ROOT = BASE_DIR / "staticfiles"


# ================== نوع المفتاح الافتراضي ==================

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# ================== إعدادات نظام الدخول ==================

# صفحة تسجيل الدخول الافتراضية
LOGIN_URL = "login"

# بعد تسجيل الدخول: الاتجاه إلى صفحة قائمة المرشحين
LOGIN_REDIRECT_URL = "candidates:list"

# بعد تسجيل الخروج: الرجوع لصفحة تسجيل الدخول
LOGOUT_REDIRECT_URL = "login"


# ================== إعدادات حركة المرشحين / المطابقة ==================

# الحد الأدنى لسنوات الخدمة المعتمد في محرك المطابقة
# يمكن تغييره لاحقاً بدون تعديل الكود
MIN_SERVICE_YEARS = int(os.getenv("MIN_SERVICE_YEARS", "8"))
