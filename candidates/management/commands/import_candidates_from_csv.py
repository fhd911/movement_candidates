import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from candidates.models import MovementCycle, Candidate


class Command(BaseCommand):
    help = "استيراد بيانات المرشحين من ملف CSV وربطهم بحركة محددة"

    def add_arguments(self, parser):
        parser.add_argument(
            "csv_path",
            type=str,
            help="مسار ملف CSV (مثلاً: data/candidates_1447.csv)",
        )
        parser.add_argument(
            "--cycle-id",
            type=int,
            required=True,
            dest="cycle_id",
            help="معرّف الحركة (MovementCycle.id) التي سيتم ربط المرشحين بها",
        )

    def handle(self, *args, **options):
        csv_path = Path(options["csv_path"])
        cycle_id = options["cycle_id"]

        if not csv_path.exists():
            raise CommandError(f"الملف غير موجود: {csv_path}")

        try:
            cycle = MovementCycle.objects.get(id=cycle_id)
        except MovementCycle.DoesNotExist:
            raise CommandError(f"لا توجد حركة بهذا المعرّف: {cycle_id}")

        self.stdout.write(
            self.style.NOTICE(
                f"✅ استيراد المرشحين للحركة: {cycle} ({cycle.year})"
            )
        )
        self.stdout.write(self.style.NOTICE(f"📄 الملف: {csv_path}"))

        created_count = 0
        updated_count = 0

        # افتح الملف مع UTF-8 (مع معالجة BOM لو موجود)
        with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)

            raw_headers = reader.fieldnames or []
            # خريطة: الهيدر بعد strip → الهيدر الأصلي
            normalized_map = { (h or "").strip(): (h or "") for h in raw_headers }

            self.stdout.write(
                self.style.NOTICE(
                    "🧩 الأعمدة الموجودة في الملف: " + ", ".join(raw_headers)
                )
            )
            self.stdout.write(
                self.style.NOTICE(
                    "🧩 بعد تنقية الفراغات: " + ", ".join(normalized_map.keys())
                )
            )

            # --- دوال مساعدة على مستوى الدالة ---

            def find_header(candidates_keywords_sets, fallback_names=None):
                """
                candidates_keywords_sets: قائمة من قوائم كلمات، نطابق لو كل الكلمات موجودة في اسم العمود (بعد strip)
                fallback_names: أسماء أعمدة متوقعة حرفيًا (بعد strip)
                """
                fallback_names = fallback_names or []

                # 1) المحاولة بالكلمات المفتاحية
                for norm_name, raw_name in normalized_map.items():
                    for keywords in candidates_keywords_sets:
                        if all(k in norm_name for k in keywords):
                            return raw_name

                # 2) المحاولة بأسماء مباشرة (لو موجودة)
                for expected in fallback_names:
                    expected = (expected or "").strip()
                    raw = normalized_map.get(expected)
                    if raw:
                        return raw

                return None

            def get_val(row, *possible_names):
                """
                قراءة قيمة من الصف مع دعم:
                - الاسم الخام كما في CSV
                - أو الاسم بعد strip (باستخدام normalized_map)
                """
                for name in possible_names:
                    if not name:
                        continue

                    # جرّب المفتاح كما هو
                    if name in row and row[name] not in (None, ""):
                        return str(row[name]).strip()

                    # جرّب النسخة المنقاة
                    stripped = name.strip()
                    raw_key = normalized_map.get(stripped)
                    if raw_key and raw_key in row and row[raw_key] not in (None, ""):
                        return str(row[raw_key]).strip()

                return ""

            # --- تحديد أعمدة الاسم والهوية ديناميكيًا ---

            name_header = find_header(
                candidates_keywords_sets=[
                    ["الاسم", "الرباعي"],
                    ["اسم", "المرشح"],
                    ["اسم", "المعلم"],
                    ["اسم", "المتقدم"],
                ],
                fallback_names=["الاسم الرباعي"],
            )

            id_header = find_header(
                candidates_keywords_sets=[
                    ["رقم", "الهوية"],
                    ["الهوية"],
                    ["السجل", "المدني"],
                ],
                fallback_names=["رقم الهوية", "السجل المدني"],
            )

            if not name_header or not id_header:
                raise CommandError(
                    "لا يمكن تحديد أعمدة الاسم أو رقم الهوية.\n"
                    f"عمود الاسم المختار: {name_header!r}\n"
                    f"عمود الهوية المختار: {id_header!r}\n"
                    "راجع أسماء الأعمدة في ملف CSV وتأكد من وجود كلمات مثل "
                    "'الاسم الرباعي' و'رقم الهوية' أو 'السجل المدني'."
                )

            self.stdout.write(
                self.style.NOTICE(
                    f"🧾 سيتم استخدام العمود '{name_header}' للاسم، "
                    f"والعمود '{id_header}' لرقم الهوية."
                )
            )

            # --- القراءة صفًا صفًا ---

            for row_num, row in enumerate(reader, start=2):  # الصف بعد العناوين

                # ===== أعمدة أساسية =====
                full_name = (row.get(name_header) or "").strip()
                national_id = (row.get(id_header) or "").strip()

                if not full_name or not national_id:
                    self.stdout.write(
                        self.style.WARNING(
                            f"تجاهل الصف {row_num}: لا يوجد اسم أو رقم هوية."
                        )
                    )
                    continue

                employee_id = get_val(row, "Id")
                mobile = get_val(row, "رقم الجوال")
                gender_raw = get_val(row, "الجنس")
                years_exp_raw = get_val(row, "عدد سنوات الخدمة في العمل الحالي")

                # ===== بيانات المؤهل والتقييم =====
                university_degree = get_val(row, "المؤهل الجامعي")
                specialization = get_val(row, "التخصص")
                degree_grade = get_val(row, "تقدير المؤهل")
                last_performance_eval = get_val(
                    row, "تقييم الأداء الوظيفي للعام الماضي"
                )

                # البريد الإلكتروني (عدة أسماء محتملة)
                email = get_val(
                    row, "البريد الإلكتروني1", "البريد الإلكتروني", "ايميل"
                )

                # ===== بيانات الترشح والمدرسة المطلوبة =====
                formations_nomination = get_val(
                    row, "الترشح على التشكيلات المدرسية"
                )
                requested_school = get_val(
                    row,
                    "المدرسة المطلوب الترشيح عليها7",
                    "المدرسة المطلوب الترشيح عليها",
                )
                cv_link = get_val(
                    row,
                    "رابط السيرة الذاتية والشواهد",
                    "رابط السيرة الذاتية والشواهد ",
                )

                # ===== بيانات نور =====
                noor_job = get_val(row, "العمل الحالي من نور")
                noor_sector = get_val(
                    row,
                    "القطاع في نور",
                    "القطاع في نور ",
                )
                noor_rank = get_val(
                    row,
                    "الرتبة من نور",
                    "الرتبة  من نور",
                )
                noor_start_date = get_val(row, "تاريخ المباشرة من نور")
                noor_school = get_val(row, "المدرسة أو مقر العمل في نور")

                # ===== تحويل الجنس إلى قيمة الموديل =====
                gender_map = {
                    "ذكر": "m",
                    "بنين": "m",
                    "أنثى": "f",
                    "بنات": "f",
                }
                gender = gender_map.get(gender_raw, "")

                # ===== تحويل سنوات الخبرة إلى Decimal =====
                if years_exp_raw:
                    try:
                        years_experience = Decimal(
                            years_exp_raw.replace(",", ".")
                        )
                    except InvalidOperation:
                        years_experience = Decimal("0")
                        self.stdout.write(
                            self.style.WARNING(
                                f"⚠️ قيمة غير صالحة لسنوات الخبرة في الصف {row_num}: "
                                f"'{years_exp_raw}' → سيتم تحويلها إلى 0."
                            )
                        )
                else:
                    years_experience = Decimal("0")

                # تعبئة الحقول الأساسية من بيانات نور لو متوفرة
                current_job = noor_job or "غير محدد"
                current_school = noor_school or "غير محددة"
                office = noor_sector or "غير محدد"

                # ===== إنشاء أو تحديث المرشح بناءً على (الحركة + رقم الهوية) =====
                defaults = {
                    "employee_id": employee_id or None,
                    "full_name": full_name,
                    "mobile": mobile or None,
                    "gender": gender or None,
                    "years_experience": years_experience,
                    "current_job": current_job,
                    "current_school": current_school,
                    "office": office,
                    "governorate": None,  # لا يوجد عمود محافظة حالياً

                    "email": email or None,
                    "university_degree": university_degree or None,
                    "specialization": specialization or None,
                    "degree_grade": degree_grade or None,
                    "last_performance_eval": last_performance_eval or None,

                    "formations_nomination": formations_nomination or None,
                    "requested_school": requested_school or None,
                    "cv_link": cv_link or None,

                    "noor_job": noor_job or None,
                    "noor_sector": noor_sector or None,
                    "noor_rank": noor_rank or None,
                    "noor_start_date": noor_start_date or None,
                    "noor_school": noor_school or None,
                }

                try:
                    candidate, created = Candidate.objects.update_or_create(
                        cycle=cycle,
                        national_id=national_id,
                        defaults=defaults,
                    )
                except InvalidOperation:
                    # المشكلة من بيانات قديمة مخزنة بقيم Decimal غير صالحة
                    self.stdout.write(
                        self.style.WARNING(
                            f"❗ خطأ Decimal للمرشح برقم هوية {national_id} في الصف {row_num}. "
                            f"سيتم حذف السجل القديم (SQL مباشر) وإعادة إنشائه بقيم صحيحة."
                        )
                    )

                    # حذف السجل القديم بدون استخدام ORM (حتى لا نحاول قراءة القيمة الفاسدة)
                    with connection.cursor() as cursor:
                        cursor.execute(
                            """
                            DELETE FROM candidates_candidate
                            WHERE cycle_id = %s AND national_id = %s
                            """,
                            [cycle.id, national_id],
                        )

                    # إنشاء سجل جديد من الصفر بقيم نظيفة
                    candidate = Candidate.objects.create(
                        cycle=cycle,
                        national_id=national_id,
                        **defaults,
                    )
                    created = True

                if created:
                    created_count += 1
                else:
                    updated_count += 1

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("✅ تم الاستيراد بنجاح."))
        self.stdout.write(
            self.style.SUCCESS(f"جديد: {created_count}, محدث: {updated_count}")
        )
