from datetime import date, timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone
from core import engine


class Command(BaseCommand):
    help = "Finalize a day's attendance (default: yesterday). Same logic as the Celery Beat task."
    def add_arguments(self, p): p.add_argument("--date")
    def handle(self, *a, **o):
        d = date.fromisoformat(o["date"]) if o["date"] else timezone.localdate() - timedelta(days=1)
        self.stdout.write(f"{engine.finalize(d)} records finalized for {d}")
