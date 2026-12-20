"""Attendance rule engine (BRD: Business rules)."""
from django.conf import settings
from django.utils import timezone
from .models import Attendance, AuditLog, Holiday, Notification, ShiftAssignment

FULL, HALF = 480, 240


def mins(td): return int(td.total_seconds() // 60)


def net_minutes(att, until=None):
    """check-out minus check-in minus recorded breaks."""
    end = att.check_out or until
    if not att.check_in or not end: return 0
    brk = sum(mins((b.end or end) - b.start) for b in att.breaks.all())
    return max(mins(end - att.check_in) - brk, 0)


def classify(net):
    if net >= FULL: return "Full Day", 1.0
    if net >= HALF: return "Half Day", 0.5
    return "Absent", 0.0


def evaluate(att):
    shift = att.assignment.shift if att.assignment else None
    if not att.check_in:
        att.classification, att.credit, att.review = "Absent", 0.0, "None"
    elif not att.check_out:
        att.classification, att.credit, att.review = "Incomplete", None, "Exception"
    else:
        att.net_minutes = net_minutes(att)
        att.classification, att.credit = classify(att.net_minutes)
        required = shift.required_minutes if shift else FULL
        att.overtime_minutes = max(att.net_minutes - required, 0)
        ci = timezone.localtime(att.check_in).replace(second=0, microsecond=0).time()
        co = timezone.localtime(att.check_out).replace(second=0, microsecond=0).time()
        deviation = bool(shift) and (ci != shift.start or co < shift.end)  # zero grace period
        if att.classification == "Absent": att.review = "Exception"
        elif deviation: att.review = "Required"
        elif att.overtime_minutes or (shift and co > shift.end): att.review = "Overtime"
        else: att.review = "None"
    if att.review == "None": att.approval = "None"
    return att


def is_working_day(d):
    return d.weekday() not in settings.WEEKLY_OFFS and not Holiday.objects.filter(date=d).exists()


def assignment_for(emp, d):
    return (ShiftAssignment.objects.select_related("shift")
            .filter(employee=emp, start_date__lte=d, end_date__gte=d, shift__active=True)
            .order_by("-id").first())


def notify(user, msg): Notification.objects.create(user=user, message=msg[:255])
def audit(user, action, detail=""): AuditLog.objects.create(actor=user, action=action, detail=detail)


def finalize(day):
    """Scheduled finalization: no check-in -> Absent, missing check-out -> Incomplete."""
    from .models import Employee
    n = 0
    if not is_working_day(day): return 0
    for e in Employee.objects.filter(active=True, role="EMPLOYEE"):
        asg = assignment_for(e, day)
        if not asg: continue
        a, _ = Attendance.objects.get_or_create(employee=e, date=day, defaults={"assignment": asg})
        if not a.check_out:
            evaluate(a); a.save(); n += 1
            if a.classification == "Incomplete":
                notify(e.user, f"Missing check-out on {day:%d %b}. Please submit a reason.")
    return n
