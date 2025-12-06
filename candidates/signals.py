# candidates/signals.py
from django.db.models.signals import pre_save
from django.dispatch import receiver

from candidates.models import Candidate
from candidates.services.screening import CandidateScreeningEngine


@receiver(pre_save, sender=Candidate)
def run_screening_before_save(sender, instance: Candidate, **kwargs):
    # نشغّل محرك المطابقة قبل الحفظ
    CandidateScreeningEngine(instance).run()
