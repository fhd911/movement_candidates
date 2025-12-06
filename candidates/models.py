from django.db import models
from django.contrib.auth import get_user_model

User = get_user_model()


class MovementCycle(models.Model):
    """
    تمثل حركة/دورة واحدة (مثلاً: حركة الإدارة المدرسية لعام 1447هـ)
    """

    name = models.CharField("اسم الحركة", max_length=100)
    year = models.CharField("العام", max_length=10)  # مثال: 1447
    is_active = models.BooleanField("نشطة؟", default=True)
    start_date = models.DateField("تاريخ البداية", null=True, blank=True)
    end_date = models.DateField("تاريخ النهاية", null=True, blank=True)

    class Meta:
        verbose_name = "حركة"
        verbose_name_plural = "الحركات"
        ordering = ["-year"]

    def __str__(self) -> str:
        return f"{self.name} ({self.year})"


class Candidate(models.Model):
    """
    بيانات المترشح الأساسية + المرحلة الحالية له في الحركة
    """

    STAGE_CHOICES = [
        ("data", "بيانات أولية"),
        ("screening", "مطابقة البيانات"),
        ("exam", "الاختبار"),
        ("interview", "المقابلة"),
        ("final", "النتيجة النهائية"),
    ]

    STATUS_CHOICES = [
        ("pending", "قيد الإجراء"),
        ("accepted", "مقبول"),
        ("rejected", "مستبعد"),
    ]

    # نوع المدرسة / الجنس لفلترة البنين عن البنات
    GENDER_CHOICES = [
        ("m", "بنين"),
        ("f", "بنات"),
    ]

    # أسباب عدم انطباق الضوابط (لقائمة منسدلة)
    RULES_FAIL_REASON_CHOICES = [
        ("", "لم يتم تحديد السبب"),
        ("outside_sector", "من خارج قطاع الإدارة المدرسية"),
        ("service_years", "سنوات الخدمة أقل من المطلوب"),
        ("qualification", "المؤهل غير مناسب"),
        ("performance_eval", "تقييم الأداء أقل من المطلوب"),
        ("disciplinary", "وجود قضايا أو ملاحظات مسلكية"),
        ("no_leadership_exp", "لا توجد خبرة/مهام قيادية كافية"),
        ("age", "العمر غير مطابق للضوابط"),
        ("other", "أخرى"),
    ]

    cycle = models.ForeignKey(
        MovementCycle,
        verbose_name="الحركة",
        on_delete=models.CASCADE,
        related_name="candidates",
    )

    # بيانات أساسية
    national_id = models.CharField("السجل المدني", max_length=20, db_index=True)
    employee_id = models.CharField(
        "رقم الوظيفة", max_length=30, blank=True, null=True
    )

    full_name = models.CharField("اسم المرشح", max_length=200, db_index=True)

    # 👇 هذا الحقل نستخدمه لفلترة مدارس البنين عن البنات
    gender = models.CharField(
        "نوع المدرسة (بنين/بنات)",
        max_length=1,
        choices=GENDER_CHOICES,
        blank=True,
        null=True,
        db_index=True,
        help_text="يحدد ما إذا كانت المدرسة تابعة للبنين أو البنات لاستخدامه في الفلاتر والتقارير.",
    )

    mobile = models.CharField("الجوال", max_length=20, blank=True, null=True)
    email = models.EmailField("البريد الإلكتروني", blank=True, null=True)

    # البيانات الوظيفية/المدرسية الأساسية (من ملفات الحركة)
    current_job = models.CharField("العمل الحالي", max_length=100)
    current_school = models.CharField("المدرسة الحالية", max_length=200)
    office = models.CharField("مكتب التعليم", max_length=100, db_index=True)
    governorate = models.CharField(
        "المحافظة", max_length=100, blank=True, null=True
    )

    # بيانات المؤهل والتقييم من ملف الإكسل
    university_degree = models.CharField(
        "المؤهل الجامعي", max_length=200, blank=True, null=True
    )
    specialization = models.CharField(
        "التخصص", max_length=200, blank=True, null=True
    )
    degree_grade = models.CharField(
        "تقدير المؤهل", max_length=100, blank=True, null=True
    )
    last_performance_eval = models.CharField(
        "تقييم الأداء للعام الماضي", max_length=100, blank=True, null=True
    )

    # بيانات الترشح على التشكيلات والمدرسة المطلوبة
    formations_nomination = models.CharField(
        "الترشح على التشكيلات المدرسية", max_length=200, blank=True, null=True
    )
    requested_school = models.CharField(
        "المدرسة المطلوب الترشيح عليها",
        max_length=255,
        blank=True,
        null=True,
        db_index=True,
    )
    cv_link = models.URLField(
        "رابط السيرة الذاتية والشواهد",
        max_length=500,
        blank=True,
        null=True,
    )

    # بيانات نور (العمل الحالي / القطاع / الرتبة / تاريخ المباشرة / المدرسة - نص خام)
    noor_current_job = models.CharField(
        "العمل الحالي (من نور)", max_length=200, blank=True, null=True
    )
    noor_sector = models.CharField(
        "القطاع (من نور)", max_length=200, blank=True, null=True
    )
    noor_rank = models.CharField(
        "الرتبة (من نور)", max_length=200, blank=True, null=True
    )
    noor_start_date = models.CharField(
        "تاريخ المباشرة (من نور - خام)", max_length=100, blank=True, null=True
    )
    noor_school = models.CharField(
        "المدرسة أو مقر العمل (من نور)", max_length=255, blank=True, null=True
    )

    # 🔍 حقول مساعدة لمحرك المطابقة (تطبيع + حسابات)
    noor_sector_norm = models.CharField(
        "القطاع (نور - بعد التطبيع)",
        max_length=200,
        blank=True,
        null=True,
        help_text="اسم القطاع كما في نور بعد توحيد الصياغة (للاستخدام في المطابقة).",
    )
    requested_sector_norm = models.CharField(
        "القطاع المطلوب (بعد التطبيع)",
        max_length=200,
        blank=True,
        null=True,
        db_index=True,
        help_text="اسم القطاع المطلوب بعد توحيد الصياغة، لسهولة مقارنة القطاعات.",
    )

    hire_date = models.DateField(
        "تاريخ المباشرة (محول من نور)",
        blank=True,
        null=True,
        help_text="تاريخ مباشرته في التعليم كقيمة تاريخية، يتم تحويله من بيانات نور إن توفرت.",
    )
    years_of_service = models.PositiveIntegerField(
        "سنوات الخدمة (محسوبة)",
        blank=True,
        null=True,
        help_text="عدد السنوات بناءً على تاريخ المباشرة المحفوظ في الحقل أعلاه.",
    )
    under_min_service = models.BooleanField(
        "أقل من الحد الأدنى للخدمة؟",
        blank=True,
        null=True,
        help_text="يتم احتسابه آليًا بناءً على الحد الأدنى المعتمد في الإعدادات.",
    )
    sector_match = models.BooleanField(
        "مطابقة قطاع الطلب لقطاع نور؟",
        blank=True,
        null=True,
        help_text="True إذا كان القطاع المطلوب مطابقًا لقطاع نور بعد التطبيع، False إذا كان مختلفًا، و None إذا تعذرت المقارنة.",
    )
    data_quality_status = models.CharField(
        "حالة اكتمال البيانات",
        max_length=20,
        blank=True,
        null=True,
        help_text="ok / missing / conflict ... حسب فحص اكتمال حقول المرشح.",
    )

    # المرحلة والحالة داخل الحركة
    stage = models.CharField(
        "المرحلة الحالية",
        max_length=20,
        choices=STAGE_CHOICES,
        default="data",
        db_index=True,
    )
    status = models.CharField(
        "الحالة",
        max_length=20,
        choices=STATUS_CHOICES,
        default="pending",
        db_index=True,
    )

    # انطباق الضوابط العامة للحركة (تعتمد على القطاع + الخدمة + الضوابط الأخرى)
    rules_ok = models.BooleanField(
        "انطبقت عليه الضوابط؟",
        null=True,
        blank=True,
        help_text="يتم تحديدها آليًا من محرك المطابقة بناءً على الضوابط المعتمدة.",
    )
    rules_fail_reason = models.CharField(
        "سبب عدم انطباق الضوابط",
        max_length=50,
        choices=RULES_FAIL_REASON_CHOICES,
        blank=True,
        null=True,
        help_text="اختر سببًا لعدم انطباق الضوابط (إن وجد).",
    )

    # تم تعديل هذا الحقل ليصبح نصيًا لتفادي مشاكل Decimal مع بيانات قديمة/عربية
    years_experience = models.CharField(
        "سنوات الخبرة",
        max_length=10,
        blank=True,
        null=True,
        help_text="يمكن كتابة السنوات بصيغة نصية، مثل: 10 أو ١٠ سنوات.",
    )

    # اعتماد بيانات المطابقة
    data_verified = models.BooleanField(
        "تم اعتماد بياناته؟",
        default=False,
        help_text="يحدد أن بيانات المرشح تمت مراجعتها واعتمادها من قبل لجنة المطابقة.",
    )
    data_verified_at = models.DateTimeField(
        "تاريخ اعتماد البيانات",
        null=True,
        blank=True,
    )
    data_verified_by = models.ForeignKey(
        User,
        verbose_name="المعتمد",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verified_candidates",
    )

    created_at = models.DateTimeField("تاريخ الإنشاء", auto_now_add=True)
    updated_at = models.DateTimeField("تاريخ آخر تحديث", auto_now=True)

    class Meta:
        verbose_name = "مرشح"
        verbose_name_plural = "المترشحون"
        constraints = [
            models.UniqueConstraint(
                fields=["cycle", "national_id"],
                name="unique_candidate_per_cycle",
            )
        ]
        ordering = ["full_name"]

    def __str__(self) -> str:
        return f"{self.full_name} - {self.national_id}"

    # 🔴 حالة حرجة (للفلاتر السريعة: يحتاج مراجعة)
    @property
    def is_critical(self) -> bool:
        """
        يعتبر المرشح في حالة حرجة إذا:
        - سنوات الخدمة أقل من الحد الأدنى، أو
        - القطاع غير مطابق، أو
        - جودة البيانات ليست ok
        """
        if self.under_min_service:
            return True
        if self.sector_match is False:
            return True
        if self.data_quality_status and self.data_quality_status != "ok":
            return True
        return False


class Committee(models.Model):
    """
    لجنة (مطابقة، اختبار، مقابلة…)
    """

    COMMITTEE_TYPE_CHOICES = [
        ("screening", "لجنة مطابقة بيانات"),
        ("exam", "لجنة اختبار"),
        ("interview", "لجنة مقابلة"),
        ("general", "أخرى"),
    ]

    name = models.CharField("اسم اللجنة", max_length=200)
    type = models.CharField("نوع اللجنة", max_length=20, choices=COMMITTEE_TYPE_CHOICES)
    office = models.CharField(
        "مكتب التعليم (إن وجد)", max_length=100, blank=True, null=True
    )

    # أعضاء اللجنة (صلاحيات العرض/الإدخال في الاستمارات)
    members = models.ManyToManyField(
        User,
        verbose_name="أعضاء اللجنة",
        blank=True,
        related_name="movement_committees",
    )

    notes = models.TextField("ملاحظات", blank=True, null=True)

    class Meta:
        verbose_name = "لجنة"
        verbose_name_plural = "اللجان"

    def __str__(self) -> str:
        return f"{self.name} - {self.get_type_display()}"


class ScreeningResult(models.Model):
    """
    نتيجة مطابقة البيانات بناءً على استمارة الضوابط
    """

    candidate = models.OneToOneField(
        Candidate,
        verbose_name="المرشح",
        on_delete=models.CASCADE,
        related_name="screening_result",
    )
    committee = models.ForeignKey(
        Committee,
        verbose_name="اللجنة",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        limit_choices_to={"type": "screening"},
    )
    done_by = models.ForeignKey(
        User,
        verbose_name="مدخل البيانات",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    has_required_experience = models.BooleanField(
        "يملك سنوات خبرة كافية", default=False
    )
    has_leadership_course = models.BooleanField(
        "دورات قيادية معتمدة", default=False
    )
    has_good_evaluation = models.BooleanField(
        "تقييم وظيفي جيد جدًا فأعلى", default=False
    )
    has_no_disciplinary_issues = models.BooleanField(
        "لا توجد قضايا أو ملاحظات مسلكية", default=False
    )

    total_score = models.DecimalField(
        "الدرجة الكلية للمطابقة", max_digits=5, decimal_places=2, default=0
    )
    is_eligible_for_exam = models.BooleanField(
        "مؤهل للاختبار؟", default=False
    )

    notes = models.TextField("ملاحظات", blank=True, null=True)
    created_at = models.DateTimeField("تاريخ الإنشاء", auto_now_add=True)
    updated_at = models.DateTimeField("تاريخ آخر تحديث", auto_now=True)

    class Meta:
        verbose_name = "نتيجة مطابقة"
        verbose_name_plural = "نتائج المطابقة"

    def __str__(self) -> str:
        return f"مطابقة - {self.candidate.full_name}"


class ExamResult(models.Model):
    """
    نتيجة الاختبار التحريري
    """

    candidate = models.OneToOneField(
        Candidate,
        verbose_name="المرشح",
        on_delete=models.CASCADE,
        related_name="exam_result",
    )
    committee = models.ForeignKey(
        Committee,
        verbose_name="لجنة الاختبار",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        limit_choices_to={"type": "exam"},
    )

    score = models.DecimalField("درجة الاختبار", max_digits=5, decimal_places=2)
    exam_date = models.DateField("تاريخ الاختبار")
    is_passed = models.BooleanField("مجتاز للاختبار؟", default=False)

    notes = models.TextField("ملاحظات", blank=True, null=True)
    created_at = models.DateTimeField("تاريخ الإنشاء", auto_now_add=True)
    updated_at = models.DateTimeField("تاريخ آخر تحديث", auto_now=True)

    class Meta:
        verbose_name = "نتيجة اختبار"
        verbose_name_plural = "نتائج الاختبار"

    def __str__(self) -> str:
        return f"اختبار - {self.candidate.full_name} ({self.score})"


class Interview(models.Model):
    """
    تقييم المقابلة الشخصية
    """

    candidate = models.OneToOneField(
        Candidate,
        verbose_name="المرشح",
        on_delete=models.CASCADE,
        related_name="interview",
    )
    committee = models.ForeignKey(
        Committee,
        verbose_name="لجنة المقابلة",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        limit_choices_to={"type": "interview"},
    )

    date = models.DateField("تاريخ المقابلة")
    time = models.TimeField("وقت المقابلة", null=True, blank=True)

    leadership = models.DecimalField("القيادة", max_digits=4, decimal_places=1)
    planning = models.DecimalField(
        "التخطيط والتنظيم", max_digits=4, decimal_places=1
    )
    communication = models.DecimalField(
        "التواصل وبناء العلاقات", max_digits=4, decimal_places=1
    )
    problem_solving = models.DecimalField(
        "حل المشكلات واتخاذ القرار", max_digits=4, decimal_places=1
    )

    total_score = models.DecimalField(
        "الدرجة الكلية للمقابلة", max_digits=5, decimal_places=2
    )
    is_recommended = models.BooleanField("موصى به؟", default=False)

    notes = models.TextField("ملاحظات", blank=True, null=True)
    created_at = models.DateTimeField("تاريخ الإنشاء", auto_now_add=True)
    updated_at = models.DateTimeField("تاريخ آخر تحديث", auto_now=True)

    class Meta:
        verbose_name = "مقابلة"
        verbose_name_plural = "المقابلات"

    def __str__(self) -> str:
        return f"مقابلة - {self.candidate.full_name}"


class CandidateLog(models.Model):
    """
    سجل لحركة المرشح بين المراحل والحالات
    """

    candidate = models.ForeignKey(
        Candidate,
        verbose_name="المرشح",
        on_delete=models.CASCADE,
        related_name="logs",
    )

    action = models.CharField("الإجراء", max_length=150)
    old_stage = models.CharField(
        "المرحلة السابقة", max_length=20, blank=True, null=True
    )
    new_stage = models.CharField(
        "المرحلة الجديدة", max_length=20, blank=True, null=True
    )
    old_status = models.CharField(
        "الحالة السابقة", max_length=20, blank=True, null=True
    )
    new_status = models.CharField(
        "الحالة الجديدة", max_length=20, blank=True, null=True
    )

    user = models.ForeignKey(
        User,
        verbose_name="المستخدم",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    timestamp = models.DateTimeField("التاريخ والوقت", auto_now_add=True)
    notes = models.TextField("ملاحظات", blank=True, null=True)

    class Meta:
        verbose_name = "سجل مرشح"
        verbose_name_plural = "سجل المترشحين"
        ordering = ["-timestamp"]

    def __str__(self) -> str:
        return f"{self.candidate.full_name} - {self.action} - {self.timestamp:%Y-%m-%d %H:%M}"
