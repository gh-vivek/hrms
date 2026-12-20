"""Demo data: HR user, 7 employees, shifts, a holiday and December-2026 history."""
import random
from datetime import date, datetime, time, timedelta
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone
from core import engine
from core.models import *

PEOPLE = [("EMP001", "Alex Morgan", "alex", "Engineering", "Late"), ("EMP002", "Sarah Wilson", "sarah", "Marketing", "General"),
          ("EMP003", "Rahul Sharma", "rahul", "Operations", "Morning"), ("EMP004", "Priya Patel", "priya", "Finance", "Late"),
          ("EMP005", "James Miller", "james", "Engineering", "General"), ("EMP006", "Riya Shah", "riya", "Design", "General"),
          ("EMP007", "Vikram Khanna", "vikram", "Marketing", "Morning")]


class Command(BaseCommand):
    def handle(self, *a, **o):
        rnd = random.Random(7)
        shifts = {n: Shift.objects.get_or_create(name=n, defaults=dict(start=time(s), end=time(s + 9), break_minutes=60))[0]
                  for n, s in (("Morning", 8), ("General", 9), ("Late", 10))}
        hru = User.objects.filter(username="hr@company.com").first() or User.objects.create_user("hr@company.com", "hr@company.com", "Hr@12345")
        Employee.objects.get_or_create(user=hru, defaults=dict(code="HR001", name="Hina Rao", role="HR"))
        Holiday.objects.get_or_create(date=date(2026, 12, 25), defaults={"name": "Christmas"})
        today = timezone.localdate()
        for code, name, un, dept, sh in PEOPLE:
            email = f"{un}@company.com"
            u = User.objects.filter(username=email).first() or User.objects.create_user(email, email, "Emp@12345")
            e, _ = Employee.objects.get_or_create(user=u, defaults=dict(
                code=code, name=name, department=Department.objects.get_or_create(name=dept)[0]))
            if e.assignments.exists(): continue
            asg = ShiftAssignment.objects.create(employee=e, shift=shifts[sh], start_date=date(2026, 12, 1), end_date=date(2027, 12, 31))
            d = date(2026, 12, 1)
            while d < today:
                if engine.is_working_day(d):
                    s = shifts[sh].start; r = rnd.random()
                    off_in, hours = (0, 9) if r < .6 else (60, 9) if r < .75 else (0, 6) if r < .88 else (0, 3.5) if r < .95 else (-60, 9)
                    if r >= .98: d += timedelta(days=1); continue    # no-show -> finalized Absent below
                    cin = timezone.make_aware(datetime.combine(d, s) + timedelta(minutes=off_in))
                    a = Attendance.objects.create(employee=e, assignment=asg, date=d, check_in=cin,
                                                  check_out=cin + timedelta(hours=hours))
                    BreakRecord.objects.create(attendance=a, start=cin + timedelta(hours=3), end=cin + timedelta(hours=4))
                    engine.evaluate(a); a.save()
                    if a.review in ("Required", "Exception") and rnd.random() < .4:
                        RegularizationRequest.objects.create(attendance=a, reason="Delayed due to transportation.")
                        a.approval = "Pending"; a.save()
                d += timedelta(days=1)
            d = date(2026, 12, 1)
            while d < today: engine.finalize(d); d += timedelta(days=1)
        self.stdout.write("Seeded. HR: hr@company.com / Hr@12345 | Employees: alex@company.com ... / Emp@12345")
