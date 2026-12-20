from datetime import date, datetime, time, timedelta
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from . import engine
from .models import *


def dt(h, m=0, d=date(2026, 12, 14)):
    return timezone.make_aware(datetime.combine(d, time(h, m)))


class EngineTests(TestCase):
    def setUp(self):
        u = User.objects.create_user("a@x.com", "a@x.com", "pw123456")
        self.e = Employee.objects.create(user=u, code="E1", name="A")
        self.sh = Shift.objects.create(name="Late", start=time(10), end=time(19), break_minutes=60)
        self.asg = ShiftAssignment.objects.create(employee=self.e, shift=self.sh, start_date=date(2026, 12, 1), end_date=date(2026, 12, 31))

    def run_case(self, cin, cout, brk=60):
        a = Attendance.objects.create(employee=self.e, assignment=self.asg, date=date(2026, 12, 14), check_in=cin, check_out=cout)
        BreakRecord.objects.create(attendance=a, start=cin + timedelta(hours=2), end=cin + timedelta(hours=2, minutes=brk))
        engine.evaluate(a)
        a.delete()
        return a.net_minutes // 60, a.classification, a.review

    def test_brd_examples(self):
        cases = [((10, 19), (8, "Full Day", "None")), ((11, 20), (8, "Full Day", "Required")),
                 ((9, 18), (8, "Full Day", "Required")), ((11, 19), (7, "Half Day", "Required")),
                 ((10, 15), (4, "Half Day", "Required")), ((10, 14), (3, "Absent", "Exception")),
                 ((10, 21), (10, "Full Day", "Overtime"))]
        for (i, o), exp in cases:
            self.assertEqual(self.run_case(dt(i), dt(o)), exp, f"{i}-{o}")

    def test_missing_checkout_and_no_checkin(self):
        a = Attendance.objects.create(employee=self.e, assignment=self.asg, date=date(2026, 12, 14), check_in=dt(10))
        engine.evaluate(a); self.assertEqual(a.classification, "Incomplete")
        a2 = Attendance(employee=self.e, assignment=self.asg, date=date(2026, 12, 15)); engine.evaluate(a2)
        self.assertEqual((a2.classification, a2.credit), ("Absent", 0.0))

    def test_exact_thresholds(self):
        self.assertEqual(engine.classify(240)[0], "Half Day"); self.assertEqual(engine.classify(480)[0], "Full Day")
        self.assertEqual(engine.classify(239)[0], "Absent")


@override_settings(WEEKLY_OFFS=[])
class ApiFlowTests(TestCase):
    def setUp(self):
        for em, role in (("hr@x.com", "HR"), ("e@x.com", "EMPLOYEE")):
            u = User.objects.create_user(em, em, "pw123456")
            Employee.objects.create(user=u, code=em[:2].upper(), name=em, role=role)
        sh = Shift.objects.create(name="G", start=time(0, 0), end=time(23, 59), break_minutes=0)
        e = Employee.objects.get(role="EMPLOYEE")
        ShiftAssignment.objects.create(employee=e, shift=sh, start_date=date(2020, 1, 1), end_date=date(2099, 1, 1))

    def api(self, email):
        c = APIClient(); tok = c.post("/api/auth/login/", {"email": email, "password": "pw123456"}, format="json").data["access"]
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {tok}"); return c

    def test_flow_and_role_isolation(self):
        self.assertEqual(APIClient().post("/api/auth/login/", {"email": "e@x.com", "password": "bad"}, format="json").status_code, 401)
        emp, hr = self.api("e@x.com"), self.api("hr@x.com")
        self.assertEqual(emp.get("/api/employees/").status_code, 403)          # role isolation
        self.assertEqual(emp.post("/api/attendance/check-in/").status_code, 200)
        self.assertEqual(emp.post("/api/attendance/check-in/").status_code, 400)  # duplicate punch
        emp.post("/api/attendance/break-start/")
        self.assertEqual(emp.post("/api/attendance/check-out/").status_code, 400)  # break still open
        emp.post("/api/attendance/break-end/")
        self.assertEqual(emp.post("/api/attendance/check-out/").status_code, 200)
        a = Attendance.objects.get(); self.assertEqual(a.classification, "Absent")  # seconds of work
        self.assertEqual(a.review, "Exception")
        r = emp.post("/api/requests/", {"attendance": a.id, "reason": "test"}, format="json"); self.assertEqual(r.status_code, 201)
        self.assertEqual(hr.post(f"/api/requests/{r.data['id']}/decide/", {"decision": "Rejected"}, format="json").status_code, 400)
        self.assertEqual(hr.post(f"/api/requests/{r.data['id']}/decide/", {"decision": "Rejected", "remarks": "no"}, format="json").status_code, 200)
        a.refresh_from_db(); self.assertEqual((a.approval, a.classification, a.noncompliant), ("Rejected", "Absent", True))
        x = hr.get("/api/reports/export/"); self.assertEqual(x.status_code, 200); self.assertTrue(x.content[:2] == b"PK")
