from datetime import timedelta
from celery import shared_task
from django.utils import timezone
from . import engine


@shared_task
def finalize_yesterday():
    return engine.finalize(timezone.localdate() - timedelta(days=1))
