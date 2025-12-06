from datetime import date
import csv
import re  # للتطبيع النصّي للقطاعات

from django.conf import settings
from django.db import transaction
from django.db.models import Q, Count
from django.core.paginator import Paginator
from django.contrib import messages
from django.views.decorators.http import require_POST
from django.shortcuts import get_object_or_404, render, redirect
from django.http import HttpResponse, HttpResponseForbidden
from django.utils import timezone
from django.contrib.auth.decorators import login_required
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.urls import reverse  # ✅ مضاف
from hijri_converter import Hijri  # للتحويل من هجري إلى ميلادي

from .models import (
    MovementCycle,
    Candidate,
    ScreeningResult,
    CandidateLog,
    Committee,
)

# ============================================================
# إعدادات عامة
# ============================================================

# الحد الأدنى لسنوات الخدمة (يُقرأ من settings مع قيمة افتراضية 8)
MIN_SERVICE_YEARS = getattr(settings, "MIN_SERVICE_YEARS", 8)


# ============================================================
# دوال صلاحيات (أدوار المستخدمين)
# ============================================================


def user_is_movement_admin(user) -> bool:
    """
    مسؤول / مشرف الحركة:
    - superuser
    - أو staff
    - أو عضو في مجموعة اسمها MovementAdmin
    """
    if not user.is_authenticated:
        return False
    if user.is_superuser or user.is_staff:
        return True
    return user.groups.filter(name="MovementAdmin").exists()


def user_is_screening_member(user) -> bool:
    """
    عضو في واحدة على الأقل من لجان المطابقة (type='screening')
    """
    if not user.is_authenticated:
        return False
    return Committee.objects.filter(type="screening", members=user).exists()


def user_can_access_candidate_screening(user, candidate) -> bool:
    """
    من له صلاحية الوصول لملف المطابقة لهذا المرشح:
    - مسؤول الحركة (admin)
    - أو عضو لجنة المطابقة المخصصة لهذا المرشح
    """
    if not user.is_authenticated:
        return False

    if user_is_movement_admin(user):
        return True

    screening = getattr(candidate, "screening_result", None)
    if (
        screening
        and screening.committee
        and screening.committee.members.filter(id=user.id).exists()
    ):
        return True

    return False


# ============================================================
# دوال مساعدة عامة للحركات والقطاعات والخدمة
# ============================================================


def _get_default_cycle():
    """
    الحركة الافتراضية:
    - النشطة is_active=True إن وجدت.
    - وإلا آخر حركة حسب العام.
    """
    active = MovementCycle.objects.filter(is_active=True).first()
    if active:
        return active
    return MovementCycle.objects.order_by("-year").first()


def _get_cycle_from_request(request):
    """
    اختيار الحركة الحالية من باراميتر cycle في الرابط.
    تعيد:
      - movements: جميع الحركات مرتبة (النشطة أولاً)
      - current_movement: الحركة الحالية (أو الافتراضية)
      - cycle_id: رقم الحركة الحالية (أو None)
    """
    movements = MovementCycle.objects.all().order_by("-is_active", "-year")
    current_movement = None

    cycle_id_param = request.GET.get("cycle")
    if cycle_id_param:
        try:
            current_movement = movements.get(id=cycle_id_param)
        except MovementCycle.DoesNotExist:
            current_movement = _get_default_cycle()
    else:
        current_movement = _get_default_cycle()

    cycle_id = current_movement.id if current_movement else None
    return movements, current_movement, cycle_id


def _normalize_sector(text: str) -> str:
    """
    توحيد اسم القطاع:
    - حذف ما بين الأقواس.
    - حذف الكلمات العامة (قطاع/مكتب/تعليم/بنين/بنات...).
    - توحيد المسافات.
    """
    if not text:
        return ""

    t = str(text)

    # إزالة ما بين الأقواس
    t = re.sub(r"\(.*?\)", "", t)

    remove_words = [
        "قطاع",
        "مكتب تعليم",
        "مكتب",
        "تعليم",
        "إدارة",
        "الادارة",
        "إدارة التعليم",
        "بنين",
        "بنات",
    ]
    for w in remove_words:
        t = t.replace(w, "")

    t = " ".join(t.split())
    return t.strip()


def _extract_requested_sector(school_name: str) -> str:
    """
    استخراج القطاع من اسم المدرسة المطلوبة،
    مثال: 'ابتدائية البديع بقطاع أبها' → 'أبها'
    """
    if not school_name:
        return ""

    text = str(school_name)
    if "قطاع" in text:
        part = text.split("قطاع", 1)[1]
    elif "مكتب" in text:
        part = text.split("مكتب", 1)[1]
    else:
        return ""

    return _normalize_sector(part)


def _years_of_service_from_hijri(hijri_str: str):
    """
    يحسب عدد سنوات الخدمة (تقريبياً) من تاريخ مباشر هجري
    بصيغة: 'dd/mm/yyyy'.
    يعيد عدداً صحيحاً أو None عند فشل التحويل.
    """
    if not hijri_str:
        return None

    try:
        parts = hijri_str.strip().split("/")
        if len(parts) != 3:
            return None

        day, month, year = [int(p) for p in parts]

        # تحويل إلى تاريخ ميلادي
        h = Hijri(year, month, day)
        g = h.to_gregorian()
        start_date = date(g.year, g.month, g.day)

        today = date.today()
        days_diff = (today - start_date).days
        if days_diff < 0:
            return 0

        years = int(days_diff // 365.25)
        return years
    except Exception:
        return None


# ============================================================
# شاشة الدخول والخروج (منصة المرشحين)
# ============================================================


def login_view(request):
    """
    شاشة دخول بسيطة تعتمد على مستخدمي Django العاديين.
    - إن كان المستخدم مسجلاً الدخول → يحوَّل بحسب دوره.
    """
    if request.user.is_authenticated:
        # توجيه ذكي حسب نوع المستخدم
        if user_is_movement_admin(request.user):
            return redirect("candidates:list")
        elif user_is_screening_member(request.user):
            return redirect("candidates:my_screening_candidates")
        else:
            return redirect("candidates:list")

    form = AuthenticationForm(request, data=request.POST or None)

    if request.method == "POST":
        if form.is_valid():
            user = form.get_user()
            login(request, user)

            next_url = request.POST.get("next") or request.GET.get("next")

            if next_url:
                return redirect(next_url)

            if user_is_movement_admin(user):
                return redirect("candidates:list")
            elif user_is_screening_member(user):
                return redirect("candidates:my_screening_candidates")
            else:
                return redirect("candidates:list")
        else:
            messages.error(
                request,
                "بيانات الدخول غير صحيحة، فضلاً تأكد من اسم المستخدم وكلمة المرور.",
            )

    return render(request, "candidates/login.html", {"form": form})


@login_required
@require_POST
def logout_view(request):
    """
    تسجيل خروج من المنصة (POST فقط).
    يوجد زر خروج في أعلى المنصة على شكل form.
    """
    logout(request)
    messages.success(request, "تم تسجيل الخروج بنجاح.")
    return redirect("login")


# ============================================================
# الصفحة الرئيسية
# ============================================================


@login_required
def home(request):
    """
    الصفحة الرئيسية:
    - توجه المستخدم حسب دوره:
      * مسؤول الحركة → قائمة المرشحين.
      * عضو لجنة المطابقة → قائمة مرشحي لجانه.
    """
    user = request.user
    if user_is_movement_admin(user):
        return redirect("candidates:list")
    elif user_is_screening_member(user):
        return redirect("candidates:my_screening_candidates")
    else:
        return redirect("candidates:list")


# ============================================================
# قائمة المرشحين (إدارة فقط)
# ============================================================


@login_required
def candidate_list(request):
    """
    دليل المترشحين مع بحث وفلاتر وإحصاءات، مع:
    - مطابقة القطاع (نور ↔ المدرسة المطلوبة).
    - سنوات الخدمة وهل هي أقل من الحد الأدنى.
    - حالة اعتماد البيانات.
    - أدوات تدقيق: غير مطابقين للقطاع / أقل من الحد الأدنى / المعتمد فقط.
    الترتيب الأساسي الآن حسب المدرسة المرشح لها لتسهيل عمل اللجان.
    """
    if not user_is_movement_admin(request.user):
        return HttpResponseForbidden("ليست لديك صلاحية الدخول إلى هذه الصفحة.")

    # 1) جميع الحركات + الحركة الحالية
    movements, current_movement, cycle_id = _get_cycle_from_request(request)

    # فلاتر البحث الأساسية
    q = (request.GET.get("q") or "").strip()
    status = (request.GET.get("status") or "").strip()
    search_type = (request.GET.get("search_type") or "name").strip()
    # فلتر البنين/البنات
    gender = (request.GET.get("gender") or "").strip()

    # فلاتر أدوات التدقيق
    mismatch_only = request.GET.get("mismatch") == "1"
    under_min_only = request.GET.get("under_min") == "1"
    verified_only = request.GET.get("verified") == "1"

    # الاستعلام الأساسي
    qs = Candidate.objects.all()
    if current_movement:
        qs = qs.filter(cycle=current_movement)

    # البحث
    if q:
        if search_type == "nid":
            qs = qs.filter(national_id__icontains=q)
        elif search_type == "school":
            qs = qs.filter(current_school__icontains=q)
        elif search_type == "job":
            qs = qs.filter(current_job__icontains=q)
        else:
            qs = qs.filter(
                Q(full_name__icontains=q)
                | Q(national_id__icontains=q)
                | Q(current_school__icontains=q)
                | Q(current_job__icontains=q)
            )

    # فلتر البنين/البنات
    if gender in ("m", "f"):
        qs = qs.filter(gender=gender)

    # فلتر الحالة
    if status:
        qs = qs.filter(status=status)

    # الإحصاءات العامة للحركة (على مستوى الحركة كاملة)
    if current_movement:
        base_qs = Candidate.objects.filter(cycle=current_movement)
        total_in_cycle = base_qs.count()
        pending_count = base_qs.filter(status="pending").count()
        accepted_count = base_qs.filter(status="accepted").count()
        rejected_count = base_qs.filter(status="rejected").count()
        verified_count = base_qs.filter(data_verified=True).count()
    else:
        base_qs = Candidate.objects.none()
        total_in_cycle = pending_count = accepted_count = rejected_count = 0
        verified_count = 0

    # حساب أعداد "غير مطابق للقطاع" و "أقل من الحد الأدنى" على مستوى الحركة
    mismatch_count = 0
    under_min_count = 0
    for c in base_qs:
        # مطابقة القطاع
        req_sec = _extract_requested_sector(c.requested_school)
        noor_sec = _normalize_sector(c.noor_sector)
        if req_sec and noor_sec and req_sec != noor_sec:
            mismatch_count += 1

        # سنوات الخدمة
        if c.noor_start_date:
            years = _years_of_service_from_hijri(str(c.noor_start_date))
            if years is not None and years < MIN_SERVICE_YEARS:
                under_min_count += 1

    stats = {
        "total_candidates": total_in_cycle,
        "pending": pending_count,
        "accepted": accepted_count,
        "rejected": rejected_count,
    }

    # الترتيب: حسب المدرسة المرشح لها، ثم حالة المرشح، ثم الاسم
    qs = qs.order_by("requested_school", "status", "full_name")

    # تحويل لليست لتطبيق فلاتر التدقيق ومعالجة بيانات المطابقة وسنوات الخدمة
    qs_list = list(qs)
    decorated_candidates = []

    for c in qs_list:
        # مطابقة القطاع
        c.requested_sector_norm = _extract_requested_sector(c.requested_school)
        c.noor_sector_norm = _normalize_sector(c.noor_sector)
        c.sector_match = bool(
            c.requested_sector_norm
            and c.noor_sector_norm
            and c.requested_sector_norm == c.noor_sector_norm
        )

        # سنوات الخدمة من تاريخ المباشرة الهجري في نور
        c.years_of_service = None
        c.under_min_service = False
        if c.noor_start_date:
            years = _years_of_service_from_hijri(str(c.noor_start_date))
            c.years_of_service = years
            if years is not None and years < MIN_SERVICE_YEARS:
                c.under_min_service = True

        # تطبيق فلاتر أدوات التدقيق (AND logic)
        if mismatch_only:
            if not (
                c.requested_sector_norm
                and c.noor_sector_norm
                and not c.sector_match
            ):
                continue

        if under_min_only and not c.under_min_service:
            continue

        if verified_only and not getattr(c, "data_verified", False):
            continue

        decorated_candidates.append(c)

    # الترقيم
    paginator = Paginator(decorated_candidates, 200)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)
    candidates = page_obj.object_list

    if page_obj.paginator.count > 0:
        page_start_index = page_obj.start_index() - 1
    else:
        page_start_index = 0

    # base_query بدون page
    params = request.GET.copy()
    params.pop("page", None)
    base_query = params.urlencode()

    context = {
        "movements": movements,
        "current_movement": current_movement,
        "cycle_id": cycle_id,
        "q": q,
        "status": status,
        "search_type": search_type,
        "gender": gender,
        "gender_choices": Candidate.GENDER_CHOICES,
        "candidates": candidates,
        "page_obj": page_obj,
        "page_start_index": page_start_index,
        "base_query": base_query,
        "stats": stats,
        # أسماء أقدم للتوافق مع القوالب
        "cycles": movements,
        "selected_cycle": current_movement,
        "total_candidates": total_in_cycle,
        "pending_count": pending_count,
        "accepted_count": accepted_count,
        "rejected_count": rejected_count,
        # الحد الأدنى لسنوات الخدمة للعرض في القالب
        "MIN_SERVICE_YEARS": MIN_SERVICE_YEARS,
        # إحصاءات التدقيق
        "mismatch_count": mismatch_count,
        "under_min_count": under_min_count,
        "verified_count": verified_count,
        # حالة فلاتر التدقيق (للتأشير على الـ checkbox)
        "mismatch_only": mismatch_only,
        "under_min_only": under_min_only,
        "verified_only": verified_only,
    }
    return render(request, "candidates/candidate_list.html", context)


# ============================================================
# تفاصيل المرشح
# ============================================================


@login_required
def candidate_detail(request, pk):
    """
    صفحة تعرض جميع بيانات المرشح الواحد بشكل منظم، مع:
    - مؤشرات المطابقة وسنوات الخدمة وعدد المنافسين على نفس المدرسة.
    """
    candidate = get_object_or_404(Candidate, pk=pk)

    # نتيجة المطابقة (إن وجدت)
    screening = getattr(candidate, "screening_result", None)

    # التحقق من الصلاحيات
    if not user_can_access_candidate_screening(request.user, candidate):
        return HttpResponseForbidden("لا تملك صلاحية عرض بيانات هذا المرشح.")

    # جميع لجان المطابقة ( للإدارة فقط )
    screening_committees = (
        Committee.objects.filter(type="screening").order_by("id")
        if user_is_movement_admin(request.user)
        else Committee.objects.none()
    )

    rules_choices = getattr(Candidate, "RULES_FAIL_REASON_CHOICES", ())

    # عدد المترشحين على نفس المدرسة المطلوبة
    same_school_count = 0
    if candidate.requested_school:
        qs = Candidate.objects.filter(requested_school=candidate.requested_school)
        if hasattr(candidate, "cycle_id") and candidate.cycle_id:
            qs = qs.filter(cycle_id=candidate.cycle_id)
        same_school_count = qs.count()

    # مقارنة القطاع
    requested_sector_norm = _extract_requested_sector(candidate.requested_school)
    noor_sector_norm = _normalize_sector(candidate.noor_sector)
    sector_mismatch = bool(
        requested_sector_norm
        and noor_sector_norm
        and requested_sector_norm != noor_sector_norm
    )

    # سنوات الخدمة
    years_of_service = None
    under_min_service = False
    if candidate.noor_start_date:
        years_of_service = _years_of_service_from_hijri(str(candidate.noor_start_date))
        if years_of_service is not None and years_of_service < MIN_SERVICE_YEARS:
            under_min_service = True

    return render(
        request,
        "candidates/candidate_detail.html",
        {
            "candidate": candidate,
            "screening": screening,
            "rules_choices": rules_choices,
            "same_school_count": same_school_count,
            "sector_mismatch": sector_mismatch,
            "requested_sector_norm": requested_sector_norm,
            "noor_sector_norm": noor_sector_norm,
            "years_of_service": years_of_service,
            "under_min_service": under_min_service,
            "MIN_SERVICE_YEARS": MIN_SERVICE_YEARS,
            "screening_committees": screening_committees,
            "is_movement_admin": user_is_movement_admin(request.user),
        },
    )


# ============================================================
# تغيير حالة الضوابط
# ============================================================


@login_required
@require_POST
@transaction.atomic
def update_rules(request, pk):
    """
    ضبط حالة: انطبقت عليه الضوابط / لم تنطبق.
    نستخدم QuerySet.update لضمان حفظ rules_ok فعلياً في قاعدة البيانات.
    تستدعيها القوالب عادة عبر:
    {% url 'candidates:update_rules' candidate.pk %}
    """
    candidate = get_object_or_404(Candidate, pk=pk)

    if not user_can_access_candidate_screening(request.user, candidate):
        return HttpResponseForbidden("لا تملك صلاحية تعديل حالة الضوابط لهذا المرشح.")

    rules_ok_value = request.POST.get("rules_ok")
    if rules_ok_value not in ("1", "0"):
        messages.error(request, "لم يتم تحديد حالة الضوابط بشكل صحيح.")
        return redirect("candidates:detail", pk=candidate.pk)

    is_rules_ok = rules_ok_value == "1"

    rules_fail_reason = ""
    if not is_rules_ok:
        rules_fail_reason = (request.POST.get("rules_fail_reason") or "").strip()
        if not rules_fail_reason:
            rules_fail_reason = "other"

    old_stage = candidate.stage
    old_status = candidate.status

    # المرحلة دائماً تصبح مطابقة الضوابط
    new_stage = "screening"
    new_status = "accepted" if is_rules_ok else "rejected"

    # تحديث فعلي في قاعدة البيانات (يتجاوز أي save مخصّص أو signals)
    Candidate.objects.filter(pk=candidate.pk).update(
        rules_ok=is_rules_ok,
        rules_fail_reason=rules_fail_reason if not is_rules_ok else "",
        stage=new_stage,
        status=new_status,
        updated_at=timezone.now(),
    )

    # إعادة تحميل الكائن بالقيم الجديدة
    candidate.refresh_from_db()

    # إنشاء / تحديث نتيجة المطابقة
    screening, created = ScreeningResult.objects.get_or_create(
        candidate=candidate,
        defaults={
            "is_eligible_for_exam": is_rules_ok,
            "has_required_experience": False,
            "has_leadership_course": False,
            "has_good_evaluation": False,
            "has_no_disciplinary_issues": False,
            "total_score": 0,
            "done_by": request.user if request.user.is_authenticated else None,
        },
    )

    if not created:
        screening.is_eligible_for_exam = is_rules_ok
        if request.user.is_authenticated:
            screening.done_by = request.user
        screening.save()

    log_msg = (
        "تم تحديد أن الضوابط انطبقت على المرشح."
        if is_rules_ok
        else "تم تحديد أن الضوابط لم تنطبق على المرشح."
    )

    CandidateLog.objects.create(
        candidate=candidate,
        action="تعديل حالة انطباق الضوابط",
        old_stage=old_stage,
        new_stage=candidate.stage,
        old_status=old_status,
        new_status=candidate.status,
        user=request.user if request.user.is_authenticated else None,
        notes=log_msg
        + (f" (سبب عدم الانطباق: {rules_fail_reason})" if not is_rules_ok else ""),
    )

    messages.success(request, log_msg)
    return redirect("candidates:detail", pk=candidate.pk)


# alias للاسم القديم لو كانت الـ urls أو القوالب تستخدمه
toggle_rules_status = update_rules


# ============================================================
# اعتماد / إلغاء اعتماد بيانات المرشح في القائمة (إدارة فقط)
# ============================================================


@login_required
@require_POST
@transaction.atomic
def toggle_data_verified(request, pk):
    """
    اعتماد / إلغاء اعتماد بيانات المرشح من شاشة القائمة.
    ✅ الاعتماد متاح فقط لمن:
      - مسؤول الحركة.
      - وانطبقت عليه الضوابط rules_ok=True
      - وحالته مقبول (status = 'accepted')
    """
    if not user_is_movement_admin(request.user):
        return HttpResponseForbidden("لا تملك صلاحية اعتماد بيانات المرشح.")

    candidate = get_object_or_404(Candidate, pk=pk)
    action = request.POST.get("action")

    if action == "verify":
        if not candidate.rules_ok or candidate.status != "accepted":
            messages.error(
                request,
                "لا يمكن اعتماد بيانات المرشح إلا بعد تحديد أن الضوابط انطبقت عليه وأن حالته (مقبول).",
            )
            return redirect(request.META.get("HTTP_REFERER", "candidates:list"))

        candidate.data_verified = True
        candidate.data_verified_at = timezone.now()
        if request.user.is_authenticated:
            candidate.data_verified_by = request.user
        msg = "تم اعتماد بيانات المرشح."
    else:
        candidate.data_verified = False
        candidate.data_verified_at = None
        candidate.data_verified_by = None
        msg = "تم إلغاء اعتماد بيانات المرشح."

    candidate.save()
    messages.success(request, msg)

    return redirect(request.META.get("HTTP_REFERER", "candidates:list"))


# ============================================================
# تصدير المرشحين المعتمدين إلى CSV (إكسل) - إدارة فقط
# ============================================================


@login_required
def export_verified_excel(request):
    """
    تصدير المرشحين الذين تم اعتماد بياناتهم إلى ملف CSV
    (يفتح في إكسل بشكل طبيعي).
    """
    if not user_is_movement_admin(request.user):
        return HttpResponseForbidden("لا تملك صلاحية تصدير المرشحين.")

    cycle_id = request.GET.get("cycle")
    qs = Candidate.objects.filter(data_verified=True)

    if cycle_id:
        qs = qs.filter(cycle_id=cycle_id)
    else:
        current = _get_default_cycle()
        if current:
            qs = qs.filter(cycle=current)

    response = HttpResponse(content_type="text/csv; charset=utf-8-sig")
    response["Content-Disposition"] = 'attachment; filename="verified_candidates.csv"'

    writer = csv.writer(response)
    writer.writerow(
        [
            "الاسم",
            "السجل المدني",
            "المدرسة الحالية",
            "العمل الحالي",
            "القطاع (نور)",
            "المدرسة المطلوبة",
            "سنوات الخدمة (تقريبي)",
            "تاريخ اعتماد البيانات",
            "اعتمدت بواسطة",
        ]
    )

    qs = qs.select_related("data_verified_by")

    for c in qs:
        # نستخدم الحقل المحسوب إن وجد، وإلا نحسب من تاريخ نور
        yos = getattr(c, "years_of_service", None)
        if yos is None and c.noor_start_date:
            yos = _years_of_service_from_hijri(str(c.noor_start_date))

        writer.writerow(
            [
                c.full_name,
                c.national_id,
                c.current_school,
                c.current_job,
                c.noor_sector,
                c.requested_school,
                yos if yos is not None else "",
                c.data_verified_at.strftime("%Y-%m-%d %H:%M")
                if c.data_verified_at
                else "",
                c.data_verified_by.get_username() if c.data_verified_by else "",
            ]
        )

    return response


# alias للاسم القديم لو كانت الـ urls تستخدمه
export_verified_candidates_excel = export_verified_excel


# ============================================================
# تقرير مطبوع للمطابقة
# ============================================================


@login_required
def candidate_screening_report(request, pk):
    """
    تقرير بسيط قابل للطباعة لمطابقة بيانات المرشح.
    """
    candidate = get_object_or_404(Candidate, pk=pk)

    if not user_can_access_candidate_screening(request.user, candidate):
        return HttpResponseForbidden("لا تملك صلاحية عرض تقرير هذا المرشح.")

    screening = getattr(candidate, "screening_result", None)

    requested_sector_norm = _extract_requested_sector(candidate.requested_school)
    noor_sector_norm = _normalize_sector(candidate.noor_sector)
    sector_mismatch = bool(
        requested_sector_norm
        and noor_sector_norm
        and requested_sector_norm != noor_sector_norm
    )

    years_of_service = None
    under_min_service = False
    if candidate.noor_start_date:
        years_of_service = _years_of_service_from_hijri(str(candidate.noor_start_date))
        if years_of_service is not None and years_of_service < MIN_SERVICE_YEARS:
            under_min_service = True

    same_school_count = 0
    if candidate.requested_school:
        qs = Candidate.objects.filter(requested_school=candidate.requested_school)
        if hasattr(candidate, "cycle_id") and candidate.cycle_id:
            qs = qs.filter(cycle_id=candidate.cycle_id)
        same_school_count = qs.count()

    rules_choices = getattr(Candidate, "RULES_FAIL_REASON_CHOICES", ())

    context = {
        "candidate": candidate,
        "screening": screening,
        "requested_sector_norm": requested_sector_norm,
        "noor_sector_norm": noor_sector_norm,
        "sector_mismatch": sector_mismatch,
        "years_of_service": years_of_service,
        "under_min_service": under_min_service,
        "same_school_count": same_school_count,
        "rules_choices": rules_choices,
        "MIN_SERVICE_YEARS": MIN_SERVICE_YEARS,
    }
    return render(request, "candidates/candidate_screening_report.html", context)


# ============================================================
# لوحة إحصاءات متقدمة للحركة (إدارة فقط)
# ============================================================


@login_required
def movement_stats(request):
    """
    لوحة إحصاءات متقدمة للحركة المختارة،
    مرتبطة بالقالب candidates/movement_stats.html
    (بطاقات علوية + الضوابط + توزيع القطاعات + ملخص الدورة).
    """
    if not user_is_movement_admin(request.user):
        return HttpResponseForbidden("ليست لديك صلاحية الدخول إلى لوحة الإحصاءات.")

    movements, current_movement, cycle_id = _get_cycle_from_request(request)

    if current_movement:
        qs = Candidate.objects.filter(cycle=current_movement)
    else:
        qs = Candidate.objects.none()

    # فلتر مبدئي للبنين/البنات
    gender = (request.GET.get("gender") or "").strip()
    if gender in ("m", "f"):
        qs = qs.filter(gender=gender)

    total_candidates = qs.count()

    # الحالات الأساسية
    pending_count = qs.filter(status="pending").count()
    accepted_count = qs.filter(status="accepted").count()
    rejected_count = qs.filter(status="rejected").count()

    def _percent(part, whole):
        if not whole:
            return 0
        return int(round((part / whole) * 100))

    # الضوابط rules_ok
    rules_ok_count = qs.filter(rules_ok=True).count()
    rules_not_ok_count = qs.filter(rules_ok=False).count()
    rules_unknown_count = qs.filter(rules_ok__isnull=True).count()

    # بطاقات الـ KPI
    eligible_count = rules_ok_count
    ineligible_count = rejected_count

    eligible_percent = _percent(eligible_count, total_candidates)
    ineligible_percent = _percent(ineligible_count, total_candidates)
    pending_percent = _percent(pending_count, total_candidates)

    verified_count = qs.filter(data_verified=True).count()

    # الأهلية للاختبار واللجان
    screening_qs = ScreeningResult.objects.filter(candidate__in=qs)
    total_screening = screening_qs.count()
    exam_eligible_count = screening_qs.filter(is_eligible_for_exam=True).count()
    not_exam_eligible_count = screening_qs.filter(is_eligible_for_exam=False).count()

    screening_ratio = _percent(total_screening, total_candidates)
    committee_ratio = _percent(
        screening_qs.filter(committee__isnull=False).count(),
        total_candidates,
    )
    # نعتبر أن القرار النهائي هو أي حالة ليست "pending"
    final_decision_ratio = _percent(
        qs.exclude(status="pending").count(),
        total_candidates,
    )

    # مطابقة القطاع + الخدمة من نور
    sector_match_count = 0
    sector_mismatch_count = 0
    under_min_service_count = 0

    for c in qs:
        req_sec = _extract_requested_sector(c.requested_school)
        noor_sec = _normalize_sector(c.noor_sector)
        if req_sec and noor_sec:
            if req_sec == noor_sec:
                sector_match_count += 1
            else:
                sector_mismatch_count += 1

        if c.noor_start_date:
            years = _years_of_service_from_hijri(str(c.noor_start_date))
            if years is not None and years < MIN_SERVICE_YEARS:
                under_min_service_count += 1

    # توزيع حسب القطاع (نعتمد قطاع نور بعد التطبيع)
    by_sector = []
    if total_candidates:
        sector_raw = (
            qs.exclude(noor_sector__isnull=True)
            .exclude(noor_sector__exact="")
            .values("noor_sector")
            .annotate(total=Count("id"))
            .order_by("noor_sector")
        )
        for row in sector_raw:
            raw_label = row["noor_sector"]
            label = _normalize_sector(raw_label) or raw_label or "غير محدد"
            count = row["total"]
            by_sector.append(
                {
                    "sector": label,
                    "total": count,
                    "percent": _percent(count, total_candidates),
                }
            )

    stats = {
        "total": total_candidates,
        "pending": pending_count,
        "accepted": accepted_count,
        "rejected": rejected_count,
    }

    context = {
        "movements": movements,
        "current_movement": current_movement,
        "cycle_id": cycle_id,
        "stats": stats,
        # بطاقات المؤشرات العلوية
        "total_candidates": total_candidates,
        "eligible_count": eligible_count,
        "ineligible_count": ineligible_count,
        "pending_count": pending_count,
        "eligible_percent": eligible_percent,
        "ineligible_percent": ineligible_percent,
        "pending_percent": pending_percent,
        # الضوابط والتدقيق
        "MIN_SERVICE_YEARS": MIN_SERVICE_YEARS,
        "below_min_service": under_min_service_count,
        # القيمتان التاليتان بوضع افتراضي 0 الآن (يمكن ربطهما لاحقاً بحقول فعلية)
        "low_performance": 0,
        "missing_docs": 0,
        "rules_ok_count": rules_ok_count,
        "rules_not_ok_count": rules_not_ok_count,
        "rules_unknown_count": rules_unknown_count,
        "verified_count": verified_count,
        "sector_match_count": sector_match_count,
        "sector_mismatch_count": sector_mismatch_count,
        # الأهلية للاختبار واللجان
        "exam_eligible_count": exam_eligible_count,
        "not_exam_eligible_count": not_exam_eligible_count,
        "screening_ratio": screening_ratio,
        "committee_ratio": committee_ratio,
        "final_decision_ratio": final_decision_ratio,
        # توزيع القطاعات
        "by_sector": by_sector,
        # فلتر البنين/البنات
        "gender": gender,
        "gender_choices": Candidate.GENDER_CHOICES,
    }
    return render(request, "candidates/movement_stats.html", context)


# ============================================================
# تصدير إحصاءات الحركة (توزيع القطاعات) إلى CSV
# ============================================================


@login_required
def movement_stats_export(request):
    """
    تصدير إحصاءات توزيع المرشحين على القطاعات في ملف CSV
    لنفس الحركة والفلاتر المستخدمة في movement_stats.
    """
    if not user_is_movement_admin(request.user):
        return HttpResponseForbidden("ليست لديك صلاحية تصدير الإحصاءات.")

    # نفس منطق اختيار الحركة الحالية
    movements, current_movement, cycle_id = _get_cycle_from_request(request)

    if current_movement:
        qs = Candidate.objects.filter(cycle=current_movement)
    else:
        qs = Candidate.objects.none()

    # نحترم فلتر الجنس لو تم تمريره في الرابط
    gender = (request.GET.get("gender") or "").strip()
    if gender in ("m", "f"):
        qs = qs.filter(gender=gender)

    total_candidates = qs.count()

    # تجهيز ملف CSV
    response = HttpResponse(content_type="text/csv; charset=utf-8-sig")
    response["Content-Disposition"] = 'attachment; filename="movement_stats.csv"'

    writer = csv.writer(response)
    writer.writerow(["القطاع", "عدد المرشحين", "النسبة من إجمالي المرشحين"])

    if not total_candidates:
        # لا توجد بيانات؛ نكتب سطر واحد فقط كملخص
        writer.writerow(["لا توجد بيانات في هذه الدورة", 0, 0])
        return response

    # نفس منطق التجميع في movement_stats
    sector_raw = (
        qs.exclude(noor_sector__isnull=True)
        .exclude(noor_sector__exact="")
        .values("noor_sector")
        .annotate(total=Count("id"))
        .order_by("noor_sector")
    )

    for row in sector_raw:
        raw_label = row["noor_sector"]
        label = _normalize_sector(raw_label) or raw_label or "غير محدد"
        count = row["total"]
        percent = round((count / total_candidates) * 100, 2)
        writer.writerow([label, count, percent])

    return response


# ============================================================
# لوحة أكثر المدارس طلباً (إدارة فقط)
# ============================================================


@login_required
def top_schools(request):
    """
    لوحة لمتابعة أكثر المدارس طلباً في الحركة المختارة،
    مع توزيع حالات المرشحين (مقبول، قيد الإجراء، مستبعد) لكل مدرسة،
    وإحصاءات عامة (عدد المدارس، المنافسة، المدرسة الأعلى طلباً)،
    وفلتر للبنين/البنات.
    """
    if not user_is_movement_admin(request.user):
        return HttpResponseForbidden("لا تملك صلاحية الدخول لهذه اللوحة.")

    movements, current_movement, cycle_id = _get_cycle_from_request(request)

    if current_movement:
        qs = Candidate.objects.filter(cycle=current_movement)
    else:
        qs = Candidate.objects.none()

    # فلتر البنين/البنات
    gender = (request.GET.get("gender") or "").strip()
    if gender in ("m", "f"):
        qs = qs.filter(gender=gender)

    # إجمالي المرشحين بعد الفلاتر
    total_candidates = qs.count()

    # تجميعة أساسية: أكثر المدارس طلباً + توزيع الحالات
    base_top_qs = (
        qs.exclude(requested_school__isnull=True)
        .exclude(requested_school__exact="")
        .values("requested_school")
        .annotate(
            count=Count("id"),
            accepted=Count("id", filter=Q(status="accepted")),
            pending=Count("id", filter=Q(status="pending")),
            rejected=Count("id", filter=Q(status="rejected")),
        )
        .order_by("-count", "requested_school")
    )

    # عدد المدارس التي عليها طلبات
    total_schools = base_top_qs.count()

    # عدد المدارس ذات منافسة (مرشحان فأكثر)
    multi_schools_count = base_top_qs.filter(count__gte=2).count()

    # المدرسة الأكثر طلباً
    top_school_name = None
    top_school_count = 0
    if total_schools > 0:
        first_row = base_top_qs[0]
        top_school_name = first_row["requested_school"]
        top_school_count = first_row["count"]

    # نحد العدد للعرض في الرسم والجدول
    top_schools_qs = base_top_qs[:100]

    context = {
        "movements": movements,
        "current_movement": current_movement,
        "cycle_id": cycle_id,
        "top_schools": top_schools_qs,
        "total_candidates": total_candidates,
        "total_schools": total_schools,
        "multi_schools_count": multi_schools_count,
        "top_school_name": top_school_name,
        "top_school_count": top_school_count,
        "gender": gender,
        "gender_choices": Candidate.GENDER_CHOICES,
    }
    return render(request, "candidates/top_schools.html", context)


# ============================================================
# شاشة مخصّصة لأعضاء لجان المطابقة – مرشحو لجنتي
# ============================================================


@login_required
def my_screening_candidates(request):
    """
    شاشة خاصة بعضو لجنة المطابقة:
    - تعرض المرشحين المحوَّلين إلى لجان المطابقة التي هو عضو فيها فقط.
    """
    user = request.user
    if not user_is_screening_member(user) and not user_is_movement_admin(user):
        return HttpResponseForbidden("لا تملك صلاحية الدخول لهذه الصفحة.")

    movements, current_movement, cycle_id = _get_cycle_from_request(request)

    my_committees = Committee.objects.filter(
        type="screening",
        members=user,
    ).distinct()

    if not my_committees.exists() and not user_is_movement_admin(user):
        qs = Candidate.objects.none()
    else:
        qs = Candidate.objects.filter(
            screening_result__committee__in=my_committees
        ).distinct()
        if current_movement:
            qs = qs.filter(cycle=current_movement)
        else:
            qs = Candidate.objects.none()

    q = (request.GET.get("q") or "").strip()
    status_filter = (request.GET.get("status") or "").strip()
    verified_filter = (request.GET.get("verified") or "").strip()
    rules_filter = (request.GET.get("rules") or "").strip()
    gender_filter = (request.GET.get("gender") or "").strip()

    if q:
        qs = qs.filter(
            Q(full_name__icontains=q)
            | Q(national_id__icontains=q)
            | Q(current_school__icontains=q)
        )

    if status_filter:
        qs = qs.filter(status=status_filter)

    if verified_filter == "1":
        qs = qs.filter(data_verified=True)
    elif verified_filter == "0":
        qs = qs.filter(data_verified=False)

    if rules_filter == "ok":
        qs = qs.filter(rules_ok=True)
    elif rules_filter == "not_ok":
        qs = qs.filter(rules_ok=False)
    elif rules_filter == "unknown":
        qs = qs.filter(rules_ok__isnull=True)

    if gender_filter in ("m", "f"):
        qs = qs.filter(gender=gender_filter)

    qs = qs.select_related("screening_result", "screening_result__committee").order_by(
        "requested_school", "full_name"
    )

    total_candidates = qs.count()
    verified_count = qs.filter(data_verified=True).count()
    rules_unknown_count = qs.filter(rules_ok__isnull=True).count()

    if total_candidates > 0:
        screening_qs = ScreeningResult.objects.filter(candidate__in=qs)
        eligible_count = screening_qs.filter(is_eligible_for_exam=True).count()
    else:
        eligible_count = 0

    paginator = Paginator(qs, 100)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)
    candidates = page_obj.object_list

    if page_obj.paginator.count > 0:
        page_start_index = page_obj.start_index() - 1
    else:
        page_start_index = 0

    params = request.GET.copy()
    params.pop("page", None)
    base_query = params.urlencode()

    context = {
        "movements": movements,
        "current_movement": current_movement,
        "cycle_id": cycle_id,
        "my_committees": my_committees,
        "candidates": candidates,
        "page_obj": page_obj,
        "page_start_index": page_start_index,
        "base_query": base_query,
        "total_candidates": total_candidates,
        "verified_count": verified_count,
        "rules_unknown_count": rules_unknown_count,
        "eligible_count": eligible_count,
        "q": q,
        "status_filter": status_filter,
        "verified_filter": verified_filter,
        "rules_filter": rules_filter,
        "gender_filter": gender_filter,
        "gender_choices": Candidate.GENDER_CHOICES,
    }
    return render(request, "candidates/my_screening_candidates.html", context)


# ============================================================
# لوحة مخصّصة للّجان – المدارس المرشح لها
# ============================================================


@login_required
def committee_dashboard(request):
    """
    شاشة مخصّصة لمتابعة المدارس والمرشحين عليها على مستوى الحركة،
    مع فلتر بنين/بنات وإحصاء توزيعهم داخل النتائج.
    """
    if not user_is_movement_admin(request.user):
        return HttpResponseForbidden("لا تملك صلاحية الدخول لهذه الصفحة.")

    movements, current_movement, cycle_id = _get_cycle_from_request(request)

    if current_movement:
        base_qs = Candidate.objects.filter(cycle=current_movement)
    else:
        base_qs = Candidate.objects.none()

    base_qs = base_qs.exclude(requested_school__isnull=True).exclude(
        requested_school__exact=""
    )

    accepted_only = request.GET.get("accepted_only") == "1"
    multi_only = request.GET.get("multi_only") == "1"
    gender = (request.GET.get("gender") or "").strip()

    qs = base_qs

    if accepted_only:
        qs = qs.filter(status="accepted")
    if gender in ("m", "f"):
        qs = qs.filter(gender=gender)

    school_groups = (
        qs.values("requested_school", "office", "governorate")
        .annotate(
            total=Count("id"),
            accepted=Count("id", filter=Q(status="accepted")),
            pending=Count("id", filter=Q(status="pending")),
            rejected=Count("id", filter=Q(status="rejected")),
            verified=Count("id", filter=Q(data_verified=True)),
        )
        .order_by("requested_school")
    )

    if multi_only:
        school_groups = school_groups.filter(total__gte=2)

    total_schools = school_groups.count()
    total_candidates = qs.count()
    multi_schools_count = school_groups.filter(total__gte=2).count()

    # توزيع بنين/بنات داخل النتائج الحالية
    male_count = qs.filter(gender="m").count()
    female_count = qs.filter(gender="f").count()

    context = {
        "movements": movements,
        "current_movement": current_movement,
        "cycle_id": cycle_id,
        "school_groups": school_groups,
        "total_schools": total_schools,
        "total_candidates": total_candidates,
        "multi_schools_count": multi_schools_count,
        "accepted_only": accepted_only,
        "multi_only": multi_only,
        "gender": gender,
        "gender_choices": Candidate.GENDER_CHOICES,
        "male_count": male_count,
        "female_count": female_count,
    }
    return render(request, "candidates/committee_dashboard.html", context)


# ============================================================
# شاشة ترتيب المرشحين لكل مدرسة
# ============================================================


@login_required
def school_ranking(request):
    """
    شاشة لترتيب المرشحين داخل كل مدرسة مرشح لها:
    - فرز واضح داخل كل مدرسة (مجموع نقاط المطابقة، اعتماد البيانات، حالة الضوابط...).
    - موجهة للإدارة أو منسقي اللجان.
    """
    if not user_is_movement_admin(request.user):
        return HttpResponseForbidden("لا تملك صلاحية الدخول لهذه الصفحة.")

    movements, current_movement, cycle_id = _get_cycle_from_request(request)

    if current_movement:
        base_qs = (
            Candidate.objects.filter(cycle=current_movement)
            .exclude(requested_school__isnull=True)
            .exclude(requested_school__exact="")
            .select_related("screening_result")
        )
    else:
        base_qs = Candidate.objects.none()

    # فلاتر
    office = (request.GET.get("office") or "").strip()
    governorate = (request.GET.get("governorate") or "").strip()
    status_filter = (request.GET.get("status") or "").strip()
    multi_only = request.GET.get("multi_only") == "1"
    gender = (request.GET.get("gender") or "").strip()

    qs = base_qs

    if office:
        qs = qs.filter(office=office)
    if governorate:
        qs = qs.filter(governorate=governorate)
    if status_filter:
        qs = qs.filter(status=status_filter)
    if gender in ("m", "f"):
        qs = qs.filter(gender=gender)

    # منطق الفرز داخل كل مدرسة
    qs = qs.order_by(
        "requested_school",
        "-data_verified",
        "-rules_ok",
        "-screening_result__is_eligible_for_exam",
        "-screening_result__total_score",
        "full_name",
    )

    # تجميع حسب المدرسة
    school_groups_all = []
    current_group = None
    current_school = None
    rank_counter = 0

    for c in qs:
        school_name = c.requested_school or "لم يحدد مدرسة"
        if current_school != school_name:
            # إغلاق المجموعة السابقة
            if current_group is not None:
                school_groups_all.append(current_group)
            # بدء مجموعة جديدة
            current_school = school_name
            rank_counter = 0
            current_group = {
                "requested_school": school_name,
                "office": c.office,
                "governorate": c.governorate,
                "candidates": [],
                "total": 0,
                "accepted": 0,
                "pending": 0,
                "rejected": 0,
                "verified": 0,
            }

        rank_counter += 1
        # إضافة رتبة داخل المدرسة
        c.rank_in_school = rank_counter
        current_group["candidates"].append(c)
        current_group["total"] += 1
        if c.status == "accepted":
            current_group["accepted"] += 1
        elif c.status == "pending":
            current_group["pending"] += 1
        elif c.status == "rejected":
            current_group["rejected"] += 1
        if c.data_verified:
            current_group["verified"] += 1

    if current_group is not None:
        school_groups_all.append(current_group)

    # عدد المدارس التي لديها أكثر من مرشح واحد
    multi_schools_count = sum(1 for g in school_groups_all if g["total"] >= 2)

    # تطبيق فلتر multi_only على مستوى المجموعات
    if multi_only:
        school_groups = [g for g in school_groups_all if g["total"] >= 2]
    else:
        school_groups = school_groups_all

    total_schools = len(school_groups)
    total_candidates = qs.count()

    # خيارات الفلاتر
    filter_base = base_qs
    office_choices = (
        filter_base.exclude(office__isnull=True)
        .exclude(office__exact="")
        .values_list("office", flat=True)
        .distinct()
        .order_by("office")
    )
    governorate_choices = (
        filter_base.exclude(governorate__isnull=True)
        .exclude(governorate__exact="")
        .values_list("governorate", flat=True)
        .distinct()
        .order_by("governorate")
    )

    context = {
        "movements": movements,
        "current_movement": current_movement,
        "cycle_id": cycle_id,
        "school_groups": school_groups,
        "total_schools": total_schools,
        "total_candidates": total_candidates,
        "multi_schools_count": multi_schools_count,
        # الفلاتر الحالية
        "office": office,
        "governorate": governorate,
        "status_filter": status_filter,
        "multi_only": multi_only,
        "gender": gender,
        # خيارات الفلاتر
        "office_choices": office_choices,
        "governorate_choices": governorate_choices,
        "gender_choices": Candidate.GENDER_CHOICES,
    }
    return render(request, "candidates/school_ranking.html", context)


# ============================================================
# شاشة توزيع المرشحين على لجان المطابقة (إدارة فقط)
# ============================================================


@login_required
def committee_assignment(request):
    """
    توزيع المرشحين (المنطبقة عليهم الضوابط وحالتهم مقبول)
    على لجان المطابقة من نوع screening.
    """
    if not user_is_movement_admin(request.user):
        return HttpResponseForbidden("لا تملك صلاحية توزيع المرشحين على اللجان.")

    movements, current_movement, cycle_id = _get_cycle_from_request(request)

    if current_movement:
        qs = Candidate.objects.filter(
            cycle=current_movement,
            rules_ok=True,
            status="accepted",
        )
    else:
        qs = Candidate.objects.none()

    office = (request.GET.get("office") or "").strip()
    governorate = (request.GET.get("governorate") or "").strip()
    committee_param = (request.GET.get("committee") or "").strip()
    requested_school = (request.GET.get("school") or "").strip()
    gender = (request.GET.get("gender") or "").strip()

    if office:
        qs = qs.filter(office=office)
    if governorate:
        qs = qs.filter(governorate=governorate)
    if requested_school:
        qs = qs.filter(requested_school__icontains=requested_school)
    if gender in ("m", "f"):
        qs = qs.filter(gender=gender)

    if committee_param == "unassigned":
        qs = qs.filter(
            Q(screening_result__isnull=True)
            | Q(screening_result__committee__isnull=True)
        )
    elif committee_param.isdigit():
        qs = qs.filter(screening_result__committee_id=int(committee_param))

    qs = qs.order_by("requested_school", "full_name")

    paginator = Paginator(qs, 100)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)
    candidates = page_obj.object_list

    if page_obj.paginator.count > 0:
        page_start_index = page_obj.start_index() - 1
    else:
        page_start_index = 0

    # base_query بدون page للترقيم في القالب
    params = request.GET.copy()
    params.pop("page", None)
    base_query = params.urlencode()

    if current_movement:
        filter_base = Candidate.objects.filter(
            cycle=current_movement,
            rules_ok=True,
            status="accepted",
        )
    else:
        filter_base = Candidate.objects.none()

    if gender in ("m", "f"):
        filter_base = filter_base.filter(gender=gender)

    office_choices = (
        filter_base.exclude(office__isnull=True)
        .exclude(office__exact="")
        .values_list("office", flat=True)
        .distinct()
        .order_by("office")
    )
    governorate_choices = (
        filter_base.exclude(governorate__isnull=True)
        .exclude(governorate__exact="")
        .values_list("governorate", flat=True)
        .distinct()
        .order_by("governorate")
    )

    screening_committees = Committee.objects.filter(type="screening").order_by("id")

    committee_summary = []
    total_assignable = filter_base.count()
    unassigned_total = filter_base.filter(
        Q(screening_result__isnull=True)
        | Q(screening_result__committee__isnull=True)
    ).count()

    for com in screening_committees:
        assigned_total = filter_base.filter(screening_result__committee=com).count()
        # نسبة تقريبية لكل لجنة من إجمالي القابلين للتوزيع
        assigned_percent = (
            int(round((assigned_total / total_assignable) * 100))
            if total_assignable
            else 0
        )
        committee_summary.append(
            {
                "committee": com,
                "assigned_total": assigned_total,
                "assigned_percent": assigned_percent,
            }
        )

    context = {
        "movements": movements,
        "current_movement": current_movement,
        "cycle_id": cycle_id,
        "candidates": candidates,
        "page_obj": page_obj,
        "page_start_index": page_start_index,
        "base_query": base_query,
        "office": office,
        "governorate": governorate,
        "committee_filter": committee_param,
        "requested_school_filter": requested_school,
        "gender": gender,
        "office_choices": office_choices,
        "governorate_choices": governorate_choices,
        "screening_committees": screening_committees,
        "committee_summary": committee_summary,
        "unassigned_total": unassigned_total,
        "total_assignable": total_assignable,
        "gender_choices": Candidate.GENDER_CHOICES,
    }
    return render(request, "candidates/committee_assignment.html", context)


# ============================================================
# توزيع آلي للمرشحين على لجان المطابقة (إدارة فقط)
# ============================================================


@login_required
@require_POST
@transaction.atomic
def auto_assign_committees(request):
    """
    توزيع آلي للمرشحين (rules_ok=True, status='accepted')
    غير الموزعين على أي لجنة مطابقة (screening) في الدورة الحالية،
    مع مراعاة الفلاتر الحالية في شاشة committee_assignment.
    يتم التوزيع بشكل متوازن قدر الإمكان بين اللجان.
    """
    if not user_is_movement_admin(request.user):
        return HttpResponseForbidden("لا تملك صلاحية توزيع المرشحين على اللجان.")

    # الحركة الحالية
    movements, current_movement, cycle_id = _get_cycle_from_request(request)
    if not current_movement:
        messages.error(request, "لا توجد حركة محددة لإجراء التوزيع.")
        return redirect("candidates:committee_assignment")

    # جميع لجان المطابقة من نوع screening
    committees = list(Committee.objects.filter(type="screening").order_by("id"))
    if not committees:
        messages.error(request, "لا توجد لجان مطابقة مضافة بعد. فضلاً أضف اللجان أولاً.")
        return redirect("candidates:committee_assignment")

    # نفس منطق filter_base في committee_assignment: مرشحون قابلون للتوزيع
    base_qs = Candidate.objects.filter(
        cycle=current_movement,
        rules_ok=True,
        status="accepted",
    )

    # فلاتر من الرابط
    office = (request.GET.get("office") or "").strip()
    governorate = (request.GET.get("governorate") or "").strip()
    requested_school = (request.GET.get("school") or "").strip()
    gender = (request.GET.get("gender") or "").strip()

    if office:
        base_qs = base_qs.filter(office=office)
    if governorate:
        base_qs = base_qs.filter(governorate=governorate)
    if requested_school:
        base_qs = base_qs.filter(requested_school__icontains=requested_school)
    if gender in ("m", "f"):
        base_qs = base_qs.filter(gender=gender)

    # المرشحون غير الموزعين على أي لجنة (داخل هذا النطاق)
    unassigned_qs = base_qs.filter(
        Q(screening_result__isnull=True) | Q(screening_result__committee__isnull=True)
    ).select_related("screening_result")

    total_to_assign = unassigned_qs.count()
    if total_to_assign == 0:
        messages.info(
            request,
            "لا يوجد مرشحون غير موزعين على أي لجنة وفق الفلاتر الحالية.",
        )
        next_url = request.META.get("HTTP_REFERER") or reverse(
            "candidates:committee_assignment"
        )
        return redirect(next_url)

    # تحميل اللجان في قاموس للرجوع السريع
    committees_by_id = {c.id: c for c in committees}

    # الأحمال الحالية لكل لجنة (داخل نفس نطاق base_qs فقط)
    loads = {}
    for com in committees:
        loads[com.id] = base_qs.filter(screening_result__committee=com).count()

    # دالة مساعدة لإرجاع أقل لجنة من حيث العدد
    def _pick_least_loaded_committee_id():
        return min(loads, key=lambda cid: loads[cid])

    assigned_counter = 0

    for candidate in unassigned_qs:
        # اختيار اللجنة ذات العدد الأقل حالياً
        committee_id = _pick_least_loaded_committee_id()
        committee_obj = committees_by_id[committee_id]

        screening, created = ScreeningResult.objects.get_or_create(
            candidate=candidate,
            defaults={
                "is_eligible_for_exam": True,
                "done_by": request.user if request.user.is_authenticated else None,
            },
        )

        old_committee = screening.committee
        old_stage = candidate.stage
        old_status = candidate.status

        screening.committee = committee_obj
        if request.user.is_authenticated:
            screening.done_by = request.user
        screening.save()

        candidate.save(update_fields=["updated_at"])

        CandidateLog.objects.create(
            candidate=candidate,
            action=f"توزيع آلي للمرشح على لجنة المطابقة: {committee_obj.name}",
            old_stage=old_stage,
            new_stage=candidate.stage,
            old_status=old_status,
            new_status=candidate.status,
            user=request.user if request.user.is_authenticated else None,
            notes=(
                f"تم توزيع المرشح آليًا على لجنة المطابقة: {committee_obj.name} "
                + (f"(اللجنة السابقة: {old_committee.name})" if old_committee else "")
            ),
        )

        # تحديث حمل اللجنة
        loads[committee_id] += 1
        assigned_counter += 1

    messages.success(
        request,
        f"تم التوزيع الآلي لـ {assigned_counter} مرشح/مرشحة على {len(committees)} لجنة مطابقة بنجاح.",
    )

    # الرجوع لنفس الشاشة مع نفس الفلاتر
    next_url = request.META.get("HTTP_REFERER")
    if next_url:
        return redirect(next_url)

    params = request.GET.urlencode()
    if params:
        return redirect(f"{reverse('candidates:committee_assignment')}?{params}")
    return redirect("candidates:committee_assignment")


# ============================================================
# إلغاء توزيع المرشحين من لجان المطابقة (إدارة فقط) – جديد
# ============================================================


@login_required
@require_POST
@transaction.atomic
def auto_unassign_committees(request):
    """
    إلغاء إسناد لجان المطابقة عن المرشحين في النتائج الحالية
    (نفس نطاق الفلاتر في committee_assignment).
    لا نحذف سجل ScreeningResult، فقط نعيد الحقل committee إلى NULL.
    """
    if not user_is_movement_admin(request.user):
        return HttpResponseForbidden("لا تملك صلاحية إلغاء توزيع المرشحين من اللجان.")

    movements, current_movement, cycle_id = _get_cycle_from_request(request)
    if not current_movement:
        messages.error(request, "لا توجد حركة محددة لإجراء الإلغاء.")
        return redirect("candidates:committee_assignment")

    base_qs = Candidate.objects.filter(
        cycle=current_movement,
        rules_ok=True,
        status="accepted",
    )

    office = (request.GET.get("office") or "").strip()
    governorate = (request.GET.get("governorate") or "").strip()
    committee_param = (request.GET.get("committee") or "").strip()
    requested_school = (request.GET.get("school") or "").strip()
    gender = (request.GET.get("gender") or "").strip()

    if office:
        base_qs = base_qs.filter(office=office)
    if governorate:
        base_qs = base_qs.filter(governorate=governorate)
    if requested_school:
        base_qs = base_qs.filter(requested_school__icontains=requested_school)
    if gender in ("m", "f"):
        base_qs = base_qs.filter(gender=gender)

    # فلتر اللجنة مثل شاشة العرض:
    if committee_param == "unassigned":
        # أصلاً غير موزعين؛ لن يكون هناك شيء لإلغائه لاحقاً
        base_qs = base_qs.filter(
            Q(screening_result__isnull=True)
            | Q(screening_result__committee__isnull=True)
        )
    elif committee_param.isdigit():
        base_qs = base_qs.filter(screening_result__committee_id=int(committee_param))

    # نريد فقط من لديهم لجنة حالية ليست NULL
    assigned_qs = base_qs.filter(
        screening_result__committee__isnull=False
    ).select_related("screening_result")

    total_to_unassign = assigned_qs.count()
    if total_to_unassign == 0:
        messages.info(
            request,
            "لا يوجد مرشحون لديهم لجنة حالية لإلغاء توزيعها وفق الفلاتر الحالية.",
        )
        next_url = request.META.get("HTTP_REFERER") or reverse(
            "candidates:committee_assignment"
        )
        return redirect(next_url)

    unassigned_counter = 0

    for candidate in assigned_qs:
        screening = candidate.screening_result
        if not screening or not screening.committee:
            continue

        old_committee = screening.committee
        old_stage = candidate.stage
        old_status = candidate.status

        screening.committee = None
        if request.user.is_authenticated:
            screening.done_by = request.user
        screening.save()

        candidate.save(update_fields=["updated_at"])

        CandidateLog.objects.create(
            candidate=candidate,
            action="إلغاء توزيع المرشح من لجنة المطابقة",
            old_stage=old_stage,
            new_stage=candidate.stage,
            old_status=old_status,
            new_status=candidate.status,
            user=request.user if request.user.is_authenticated else None,
            notes=f"تم إلغاء إسناد لجنة المطابقة السابقة: {old_committee.name}",
        )

        unassigned_counter += 1

    messages.success(
        request,
        f"تم إلغاء توزيع {unassigned_counter} مرشح/مرشحة من لجان المطابقة بنجاح.",
    )

    next_url = request.META.get("HTTP_REFERER")
    if next_url:
        return redirect(next_url)

    params = request.GET.urlencode()
    if params:
        return redirect(f"{reverse('candidates:committee_assignment')}?{params}")
    return redirect("candidates:committee_assignment")


# ============================================================
# تحويل مرشح واحد إلى لجنة مطابقة - إدارة فقط
# ============================================================


@login_required
@require_POST
@transaction.atomic
def assign_candidate_to_committee(request, pk):
    """
    تحويل مرشح واحد إلى لجنة مطابقة (Committee من نوع screening).
    """
    if not user_is_movement_admin(request.user):
        return HttpResponseForbidden("لا تملك صلاحية تحويل المرشح إلى لجنة.")

    candidate = get_object_or_404(Candidate, pk=pk)

    if not candidate.rules_ok or candidate.status != "accepted":
        messages.error(
            request,
            "لا يمكن تحويل المرشح للجنة إلا بعد انطباق الضوابط وأن تكون حالته (مقبول).",
        )
        return redirect(
            request.META.get("HTTP_REFERER", "candidates:committee_assignment")
        )

    committee_id = (request.POST.get("committee") or "").strip()

    if not committee_id:
        messages.error(request, "فضلاً اختر لجنة أولاً.")
        return redirect(
            request.META.get("HTTP_REFERER", "candidates:committee_assignment")
        )

    try:
        committee_obj = Committee.objects.get(id=committee_id, type="screening")
    except Committee.DoesNotExist:
        messages.error(request, "اللجنة المحددة غير موجودة أو ليست لجنة مطابقة.")
        return redirect(
            request.META.get("HTTP_REFERER", "candidates:committee_assignment")
        )

    screening, created = ScreeningResult.objects.get_or_create(
        candidate=candidate,
        defaults={
            "is_eligible_for_exam": True,
            "done_by": request.user if request.user.is_authenticated else None,
        },
    )

    old_committee = screening.committee
    old_stage = candidate.stage
    old_status = candidate.status

    screening.committee = committee_obj
    screening.save()

    candidate.save(update_fields=["updated_at"])

    CandidateLog.objects.create(
        candidate=candidate,
        action=f"تحويل المرشح إلى لجنة المطابقة: {committee_obj.name}",
        old_stage=old_stage,
        new_stage=candidate.stage,
        old_status=old_status,
        new_status=candidate.status,
        user=request.user if request.user.is_authenticated else None,
        notes=(
            f"تم تحويل المرشح إلى لجنة المطابقة: {committee_obj.name} "
            + (f"(اللجنة السابقة: {old_committee.name})" if old_committee else "")
        ),
    )

    messages.success(
        request, f"تم تحويل المرشح إلى لجنة المطابقة: {committee_obj.name} بنجاح."
    )

    next_url = request.POST.get("next") or request.META.get(
        "HTTP_REFERER", "candidates:committee_assignment"
    )
    return redirect(next_url)
