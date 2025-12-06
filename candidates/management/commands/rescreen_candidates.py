# candidates/management/commands/rescreen_candidates.py
from django.core.management.base import BaseCommand

from candidates.models import Candidate
from candidates.services.screening import CandidateScreeningEngine


class Command(BaseCommand):
    help = "إعادة حساب المطابقة وسنوات الخدمة لكل المرشحين"

    def handle(self, *args, **options):
        qs = Candidate.objects.all().order_by("id")
        total = qs.count()
        if not total:
            self.stdout.write("لا يوجد مرشحون.")
            return

        self.stdout.write(f"سيتم فحص {total} مرشح/ة...")

        updated = []
        for idx, c in enumerate(qs, start=1):
            CandidateScreeningEngine(c).run()
            updated.append(c)
            if idx % 200 == 0:
                Candidate.objects.bulk_update(
                    updated,
                    [
                        "years_of_service",
                        "under_min_service",
                        "sector_match",
                        "data_quality_status",
                        "rules_ok",
                    ],
                )
                updated = []
                self.stdout.write(f"- تم تحديث {idx} مرشح/ة...")

        if updated:
            Candidate.objects.bulk_update(
                updated,
                [
                    "years_of_service",
                    "under_min_service",
                    "sector_match",
                    "data_quality_status",
                    "rules_ok",
                ],
            )

        self.stdout.write(self.style.SUCCESS("اكتمل فحص المرشحين بنجاح."))
