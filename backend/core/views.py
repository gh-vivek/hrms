import calendar
import io
from datetime import date, datetime, time

import pandas as pd
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, BasePermission
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken

from . import engine
from .models import (Attendance, BreakRecord, Department, Employee, Notification,
                     RegularizationRequest, Shift, ShiftAssignment)


class IsHR(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u.is_authenticated and hasattr(u, "employee") and u.employee.role == "HR" and u.employee.active)


def err(msg, code=400): return Response({"detail": msg}, status=code)
def hm(m): return f"{m // 60}h {m % 60:02d}m"
def t(dt): return timezone.localtime(dt).strftime("%H:%M") if dt else None


def month_bounds(s):
    try: y, m = map(int, (s or "").split("-"))
    except ValueError: y, m = timezone.localdate().year, timezone.localdate().month
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def att_item(a):
    sh = a.assignment.shift if a.assignment else None
    req = getattr(a, "request", None) if hasattr(a, "request") else None
    return {"id": a.id, "date": a.date.isoformat(), "check_in": t(a.check_in), "check_out": t(a.check_out),
            "assigned": f"{sh.start:%H:%M} – {sh.end:%H:%M}" if sh else "-",
            "net_minutes": a.net_minutes, "net": hm(a.net_minutes), "classification": a.classification,
            "credit": a.credit, "review": a.review, "approval": a.approval,
            "overtime_minutes": a.overtime_minutes, "noncompliant": a.noncompliant,
            "needs_reason": a.review in ("Required", "Exception") and a.approval == "None",
            "late_minutes": max(engine.mins(timezone.localtime(a.check_in).replace(tzinfo=None) -
                                datetime.combine(a.date, sh.start)), 0) if (sh and a.check_in) else 0}


def req_item(r):
    e = r.attendance.employee
    return {"id": r.id, "status": r.decision, "reason": r.reason, "remarks": r.remarks,
            "employee": e.name, "code": e.code, "department": e.department.name if e.department else "",
            "attendance": att_item(r.attendance)}


def emp_item(e):
    asg = engine.assignment_for(e, timezone.localdate())
    return {"id": e.id, "code": e.code, "name": e.name, "email": e.user.email, "role": e.role, "active": e.active,
            "department": e.department.name if e.department else "",
            "shift": f"{asg.shift.start:%H:%M} – {asg.shift.end:%H:%M}" if asg else "-"}


def shift_item(s):
    return {"id": s.id, "name": s.name, "start": f"{s.start:%H:%M}", "end": f"{s.end:%H:%M}",
            "break_minutes": s.break_minutes, "required_minutes": s.required_minutes, "active": s.active}


def parse_time(v): return datetime.strptime(str(v).strip(), "%H:%M").time()


# ---------- auth ----------
@api_view(["POST"])
@permission_classes([AllowAny])
def login(request):
    u = authenticate(username=str(request.data.get("email", "")).lower().strip(),
                     password=request.data.get("password", ""))
    if not u or not hasattr(u, "employee") or not u.employee.active:
        return err("Invalid email or password", 401)
    e = u.employee
    engine.audit(u, "login")
    return Response({"access": str(RefreshToken.for_user(u).access_token), "role": e.role, "name": e.name,
                     "email": u.email, "code": e.code, "department": e.department.name if e.department else ""})


# ---------- employee punches ----------
@api_view(["GET"])
def today(request):
    e, d = request.user.employee, timezone.localdate()
    a = Attendance.objects.filter(employee=e, date=d).first()
    asg = engine.assignment_for(e, d)
    state, worked = "idle", 0
    if a and a.check_in:
        state = "done" if a.check_out else ("on_break" if a.breaks.filter(end__isnull=True).exists() else "working")
        worked = a.net_minutes if a.check_out else engine.net_minutes(a, timezone.now())
        if state == "on_break":
            ob = a.breaks.filter(end__isnull=True).first()
            worked = max(worked, 0)
    start, end = month_bounds(d.strftime("%Y-%m"))
    qs = Attendance.objects.filter(employee=e, date__range=(start, end))
    hol = None if engine.is_working_day(d) else "Holiday / weekly off"
    return Response({
        "name": e.name, "shift": shift_item(asg.shift) if asg else None, "holiday": hol, "state": state,
        "worked_minutes": worked, "attendance": att_item(a) if a else None,
        "summary": {k: qs.filter(classification=k).count() for k in ("Full Day", "Half Day", "Absent")}})


def _open_attendance(request):
    return Attendance.objects.filter(employee=request.user.employee, date=timezone.localdate(),
                                     check_in__isnull=False, check_out__isnull=True).first()


@api_view(["POST"])
def check_in(request):
    e, d = request.user.employee, timezone.localdate()
    if e.role != "EMPLOYEE": return err("Only employees record attendance", 403)
    if not engine.is_working_day(d): return err("Today is a holiday or weekly off")
    asg = engine.assignment_for(e, d)
    if not asg: return err("No shift assigned for today")
    a = Attendance.objects.filter(employee=e, date=d).first()
    if a: return err("Already checked in today" if a.check_in else "Today has already been finalized")
    a = Attendance.objects.create(employee=e, assignment=asg, date=d, check_in=timezone.now())
    engine.audit(request.user, "check_in", str(a.id))
    return Response({"ok": True})


@api_view(["POST"])
def check_out(request):
    a = _open_attendance(request)
    if not a: return err("No active check-in found")
    if a.breaks.filter(end__isnull=True).exists(): return err("End your break before checking out")
    a.check_out = timezone.now()
    engine.evaluate(a); a.save()
    engine.audit(request.user, "check_out", f"{a.id} {a.classification}")
    if a.review in ("Required", "Exception"):
        engine.notify(request.user, f"Shift deviation on {a.date:%d %b}. Please submit a reason.")
    return Response({"ok": True, "attendance": att_item(a)})


@api_view(["POST"])
def break_start(request):
    a = _open_attendance(request)
    if not a: return err("Check in first")
    if a.breaks.filter(end__isnull=True).exists(): return err("A break is already running")
    BreakRecord.objects.create(attendance=a, start=timezone.now())
    return Response({"ok": True})


@api_view(["POST"])
def break_end(request):
    a = _open_attendance(request)
    b = a.breaks.filter(end__isnull=True).first() if a else None
    if not b: return err("No running break")
    b.end = timezone.now(); b.save()
    return Response({"ok": True})


@api_view(["GET"])
def history(request):
    e = request.user.employee
    if e.role == "HR" and request.query_params.get("employee"):
        e = Employee.objects.get(pk=request.query_params["employee"])
    s, en = month_bounds(request.query_params.get("month"))
    qs = (Attendance.objects.filter(employee=e, date__range=(s, en))
          .select_related("assignment__shift").order_by("-date"))
    return Response({"month": s.strftime("%Y-%m"), "items": [att_item(a) for a in qs]})


# ---------- regularization ----------
@api_view(["GET", "POST"])
def requests_view(request):
    e = request.user.employee
    if request.method == "POST":
        a = Attendance.objects.filter(pk=request.data.get("attendance"), employee=e).first()
        reason = str(request.data.get("reason", "")).strip()
        if not a: return err("Attendance record not found", 404)
        if not reason: return err("Please enter a reason")
        if a.review not in ("Required", "Exception") or a.approval != "None":
            return err("This record does not need a reason or already has a request")
        r = RegularizationRequest.objects.create(attendance=a, reason=reason)
        a.approval = "Pending"; a.save()
        for hr in Employee.objects.filter(role="HR", active=True):
            engine.notify(hr.user, f"{e.name} submitted a request for {a.date:%d %b}")
        engine.audit(request.user, "request_submitted", str(r.id))
        return Response(req_item(r), status=201)
    base = RegularizationRequest.objects.select_related("attendance__employee__department",
                                                        "attendance__assignment__shift")
    if e.role == "HR":
        qs = base.order_by("decision", "-created")[:60]   # 'Pending' sorts before Approved/Rejected? see below
        items = sorted(qs, key=lambda r: (r.decision != "Pending", -r.id))
        return Response({"awaiting": [], "items": [req_item(r) for r in items]})
    aw = (Attendance.objects.filter(employee=e, review__in=("Required", "Exception"), approval="None")
          .select_related("assignment__shift").order_by("-date")[:30])
    own = base.filter(attendance__employee=e).order_by("-id")[:30]
    return Response({"awaiting": [att_item(a) for a in aw], "items": [req_item(r) for r in own]})


@api_view(["POST"])
@permission_classes([IsHR])
def decide(request, pk):
    r = RegularizationRequest.objects.select_related("attendance__employee__user").filter(pk=pk).first()
    if not r: return err("Request not found", 404)
    if r.decision != "Pending": return err("Already decided")
    dec, remarks = request.data.get("decision"), str(request.data.get("remarks", "")).strip()
    if dec not in ("Approved", "Rejected"): return err("Decision must be Approved or Rejected")
    if dec == "Rejected" and not remarks: return err("Remarks are required to reject")
    a = r.attendance   # actual hours / classification are never changed by the decision
    r.decision, r.remarks, r.reviewer, r.decided_at = dec, remarks, request.user.employee, timezone.now()
    r.save()
    a.approval = dec; a.noncompliant = dec == "Rejected"; a.save()
    engine.notify(a.employee.user, f"Your request for {a.date:%d %b} was {dec.lower()}.")
    engine.audit(request.user, f"request_{dec.lower()}", str(r.id))
    return Response(req_item(r))


# ---------- HR: employees, shifts, assignments ----------
@api_view(["GET", "POST"])
@permission_classes([IsHR])
def employees(request):
    if request.method == "GET":
        q = request.query_params.get("q", "").strip()
        qs = Employee.objects.select_related("department", "user").filter(role="EMPLOYEE").order_by("code")
        if q: qs = qs.filter(Q(name__icontains=q) | Q(code__icontains=q))
        if request.query_params.get("department"): qs = qs.filter(department__name=request.query_params["department"])
        return Response({"total": Employee.objects.filter(role="EMPLOYEE").count(), "items": [emp_item(e) for e in qs]})
    d = request.data
    name, email, pw = (str(d.get(k, "")).strip() for k in ("name", "email", "password"))
    if not name or "@" not in email or len(pw) < 8: return err("Name, valid email and 8+ char password are required")
    email = email.lower()
    if User.objects.filter(username=email).exists(): return err("Email already in use")
    with transaction.atomic():
        u = User.objects.create_user(username=email, email=email, password=pw)
        n = Employee.objects.count() + 1
        while Employee.objects.filter(code=f"EMP{n:03d}").exists(): n += 1
        dept = Department.objects.get_or_create(name=d["department"].strip())[0] if str(d.get("department", "")).strip() else None
        e = Employee.objects.create(user=u, code=f"EMP{n:03d}", name=name, department=dept,
                                    role=d.get("role") if d.get("role") in ("HR", "EMPLOYEE") else "EMPLOYEE")
    engine.audit(request.user, "employee_created", e.code)
    return Response(emp_item(e), status=201)


@api_view(["PATCH"])
@permission_classes([IsHR])
def employee_detail(request, pk):
    e = Employee.objects.filter(pk=pk).first()
    if not e: return err("Not found", 404)
    if "active" in request.data: e.active = bool(request.data["active"]); e.user.is_active = e.active; e.user.save()
    if request.data.get("name"): e.name = request.data["name"]
    e.save()
    engine.audit(request.user, "employee_updated", e.code)
    return Response(emp_item(e))


@api_view(["GET", "POST"])
def shifts(request):
    if request.method == "GET":
        return Response([shift_item(s) for s in Shift.objects.order_by("start")])
    if not IsHR().has_permission(request, None): return err("HR only", 403)
    d = request.data
    try:
        s = Shift(name=str(d["name"]).strip(), start=parse_time(d["start"]), end=parse_time(d["end"]),
                  break_minutes=int(d.get("break_minutes", 60)))
    except (KeyError, ValueError): return err("Provide name, start and end (HH:MM) and numeric break minutes")
    if not s.name or s.required_minutes <= 0: return err("Invalid shift timings")
    if Shift.objects.filter(name=s.name).exists(): return err("Shift name already exists")
    s.save(); engine.audit(request.user, "shift_created", s.name)
    return Response(shift_item(s), status=201)


@api_view(["PATCH"])
@permission_classes([IsHR])
def shift_detail(request, pk):
    s = Shift.objects.filter(pk=pk).first()
    if not s: return err("Not found", 404)
    try:
        for k in ("start", "end"):
            if k in request.data: setattr(s, k, parse_time(request.data[k]))
        if "break_minutes" in request.data: s.break_minutes = int(request.data["break_minutes"])
    except ValueError: return err("Invalid value")
    if "active" in request.data: s.active = bool(request.data["active"])
    s.save(); engine.audit(request.user, "shift_updated", s.name)
    return Response(shift_item(s))


@api_view(["POST"])
@permission_classes([IsHR])
def assign_shift(request):
    d = request.data
    try:
        e, s = Employee.objects.get(pk=d["employee"]), Shift.objects.get(pk=d["shift"], active=True)
        a, b = date.fromisoformat(d["start_date"]), date.fromisoformat(d["end_date"])
    except (KeyError, ValueError, Employee.DoesNotExist, Shift.DoesNotExist):
        return err("Provide valid employee, shift and dates (YYYY-MM-DD)")
    if b < a: return err("End date is before start date")
    ShiftAssignment.objects.create(employee=e, shift=s, start_date=a, end_date=b)
    engine.audit(request.user, "shift_assigned", f"{e.code} {s.name} {a}..{b}")
    return Response({"ok": True})


# ---------- dashboard, reports, notifications ----------
@api_view(["GET"])
@permission_classes([IsHR])
def dashboard(request):
    d = timezone.localdate()
    qs = Attendance.objects.filter(date=d, employee__role="EMPLOYEE")
    c = {k: qs.filter(classification=k).count() for k in ("Full Day", "Half Day", "Absent")}
    done = sum(c.values()) or 1
    return Response({"total": Employee.objects.filter(role="EMPLOYEE", active=True).count(),
                     "full": c["Full Day"], "half": c["Half Day"], "absent": c["Absent"],
                     "working": qs.filter(classification="Pending", check_in__isnull=False).count(),
                     "pct": {k: round(v * 100 / done) for k, v in c.items()},
                     "pending_requests": RegularizationRequest.objects.filter(decision="Pending").count()})


def report_data(month):
    s, en = month_bounds(month)
    emps = Employee.objects.filter(role="EMPLOYEE", active=True).order_by("code")
    recs = (Attendance.objects.filter(date__range=(s, en), employee__in=emps)
            .select_related("employee", "assignment__shift").order_by("date"))
    rows, daily, late, weekly, credit, counted = {}, [], 0, [0] * 7, 0.0, 0
    for e in emps: rows[e.id] = {"code": e.code, "name": e.name, "full": 0, "half": 0, "absent": 0}
    for a in recs:
        i = att_item(a); r = rows[a.employee_id]
        key = {"Full Day": "full", "Half Day": "half", "Absent": "absent"}.get(a.classification)
        if key:
            r[key] += 1; counted += 1; credit += a.credit or 0
            if key != "absent": weekly[a.date.weekday()] += 1
        if i["late_minutes"] > 0: late += 1
        daily.append({"Employee": a.employee.name, "Code": a.employee.code, "Date": a.date, "Shift": i["assigned"],
                      "Check-in": i["check_in"], "Check-out": i["check_out"], "Net hours": round(a.net_minutes / 60, 2),
                      "Classification": a.classification, "Day credit": a.credit, "Review": a.review,
                      "Approval": a.approval, "Overtime (min)": a.overtime_minutes})
    return {"month": s.strftime("%Y-%m"), "rate": round(credit * 100 / counted, 1) if counted else 0.0,
            "late": late, "weekly": weekly, "rows": list(rows.values())}, daily


@api_view(["GET"])
@permission_classes([IsHR])
def reports(request):
    return Response(report_data(request.query_params.get("month"))[0])


@api_view(["GET"])
@permission_classes([IsHR])
def export_excel(request):
    summary, daily = report_data(request.query_params.get("month"))
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        pd.DataFrame(summary["rows"]).rename(columns={"code": "Code", "name": "Employee", "full": "Full Day",
                                                       "half": "Half Day", "absent": "Absent"}).to_excel(w, sheet_name="Summary", index=False)
        pd.DataFrame(daily).to_excel(w, sheet_name="Daily", index=False)
    engine.audit(request.user, "report_exported", summary["month"])
    resp = HttpResponse(buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="attendance_{summary["month"]}.xlsx"'
    return resp


@api_view(["GET"])
def notifications(request):
    qs = Notification.objects.filter(user=request.user).order_by("-id")[:15]
    out = [{"id": n.id, "message": n.message, "when": timezone.localtime(n.created).strftime("%d %b %H:%M")} for n in qs]
    Notification.objects.filter(user=request.user, read=False).update(read=True)
    return Response(out)
