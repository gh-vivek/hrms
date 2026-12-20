import os
import threading
from datetime import date

from kivy.clock import Clock
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.scrollview import ScrollView
from kivy.uix.screenmanager import NoTransition
from kivy.uix.spinner import Spinner
from kivy.utils import get_color_from_hex as hx
from kivymd.app import MDApp
from kivymd.toast import toast
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDFlatButton, MDRaisedButton
from kivymd.uix.card import MDCard
from kivymd.uix.label import MDLabel
from kivymd.uix.screen import MDScreen
from kivymd.uix.screenmanager import MDScreenManager
from kivymd.uix.textfield import MDTextField

from api import Api

BLUE, INK, MUTED, BG = "#2563EB", "#0F172A", "#64748B", "#F8FAFC"
COLORS = {"Full Day": "#166534", "Half Day": "#B45309", "Absent": "#B91C1C", "Incomplete": "#7C3AED",
          "Pending": MUTED, "Approved": "#166534", "Rejected": "#B91C1C"}
HR_TABS = [("Home", "hr_home"), ("Staff", "staff"), ("Shifts", "shifts"), ("Requests", "requests")]
EMP_TABS = [("Home", "emp_home"), ("Attendance", "history"), ("Requests", "requests"), ("Profile", "profile")]


def L(text, style="Body1", color=INK, **kw):
    return MDLabel(text=str(text), font_style=style, markup=True, adaptive_height=True,
                   theme_text_color="Custom", text_color=hx(color), **kw)


def card(*kids, bg="#FFFFFF"):
    c = MDCard(orientation="vertical", padding=dp(14), spacing=dp(4), size_hint_y=None, adaptive_height=True,
               md_bg_color=hx(bg), radius=[dp(14)], elevation=1)
    for k in kids:
        c.add_widget(k)
    return c


def btn(text, cb, bg=BLUE, flat=False):
    if flat:
        return MDFlatButton(text=text, theme_text_color="Custom", text_color=hx(BLUE), on_release=lambda *_: cb())
    return MDRaisedButton(text=text, md_bg_color=hx(bg), size_hint_x=1, on_release=lambda *_: cb())


def hm(m): return f"{m // 60:02d}:{m % 60:02d}"
def nice_date(s): return date.fromisoformat(s).strftime("%a %d %b")


def comparison(a):
    late = f" · Late: {a['late_minutes']} min" if a["late_minutes"] else ""
    return card(L("Shift comparison", "Subtitle1"), L(f"Assigned: {a['assigned']}", color=MUTED),
                L(f"Actual: {a['check_in'] or '--'} – {a['check_out'] or '--'}", color=MUTED),
                L(f"Net: {a['net']} · {a['classification']}{late}", color=COLORS.get(a["classification"], INK)),
                bg="#EFF6FF")


class Page(MDScreen):
    title, nav = "", True

    def __init__(self, **kw):
        super().__init__(**kw)
        root = MDBoxLayout(orientation="vertical", md_bg_color=hx(BG))
        self.head = L(self.title, "H5", padding=(dp(20), dp(24), dp(20), dp(4)))
        self.body = MDBoxLayout(orientation="vertical", adaptive_height=True, padding=dp(16), spacing=dp(12))
        sv = ScrollView()
        sv.add_widget(self.body)
        root.add_widget(self.head)
        root.add_widget(sv)
        self.bar = MDBoxLayout(size_hint_y=None, height=dp(56), md_bg_color=hx("#FFFFFF"))
        if self.nav:
            root.add_widget(self.bar)
        self.add_widget(root)

    @property
    def app(self): return MDApp.get_running_app()

    def on_pre_enter(self, *a):
        self.head.text = self.title
        self.bar.clear_widgets()
        if self.nav:
            for label, scr in self.app.tabs:
                self.bar.add_widget(MDFlatButton(
                    text=label, size_hint_x=1, theme_text_color="Custom",
                    text_color=hx(BLUE if scr == self.name else MUTED), on_release=lambda *_, s=scr: self.app.go(s)))
        self.body.clear_widgets()
        self.refresh()

    def refresh(self): pass

    def show(self, *widgets):
        self.body.clear_widgets()
        for w in widgets:
            self.body.add_widget(w)

    def back(self, target):
        return btn("← Back", lambda: self.app.go(target), flat=True)


class LoginScreen(Page):
    title, nav = "HRMS", False

    def refresh(self):
        self.server = MDTextField(hint_text="Server URL", text=self.app.api.base)
        self.email = MDTextField(hint_text="Email address")
        self.pw = MDTextField(hint_text="Password", password=True)
        self.show(L("Welcome back", "H6"), L("Sign in to your workspace", color=MUTED), self.server, self.email,
                  self.pw, btn("Sign in", self.submit), L("Contact your HR administrator for access", "Caption", MUTED))

    def submit(self):
        a = self.app
        a.api.base = self.server.text.strip().rstrip("/")
        a.run(lambda: a.api.login(self.email.text.strip(), self.pw.text), a.on_login)


class EmpHome(Page):
    title = "Home"

    def on_enter(self, *a): self.ev = Clock.schedule_interval(lambda dt: self.refresh(), 30)
    def on_leave(self, *a): self.ev.cancel()

    def refresh(self):
        self.app.run(lambda: self.app.api.get("/attendance/today/"), self.render)

    def act(self, what):
        self.app.run(lambda: self.app.api.post(f"/attendance/{what}/"), lambda r: (toast("Done"), self.refresh()))

    def render(self, d):
        sh, st, a = d["shift"], d["state"], d["attendance"]
        w = [L(f"Hello, {d['name'].split()[0]}", "H6")]
        if d["holiday"]:
            w.append(card(L(d["holiday"], "Subtitle1"), L("No attendance required today.", color=MUTED)))
        elif not sh:
            w.append(card(L("No shift assigned", "Subtitle1"), L("Contact your HR administrator.", color=MUTED)))
        else:
            req = sh["required_minutes"]
            w.append(card(L("Today's shift", "Caption", MUTED), L(f"{sh['start']} – {sh['end']}", "H6"),
                          L(f"{req // 60} working hours · {sh['break_minutes']} min break", "Caption", MUTED)))
            status = {"idle": "Not checked in", "working": "Currently working", "on_break": "On break",
                      "done": "Shift completed"}[st]
            w.append(card(L(f"{hm(d['worked_minutes'])} / {hm(req)} hrs", "H5", BLUE), L(status, color=MUTED),
                          L(f"Check-in: {a['check_in']}" if a else "", "Caption", MUTED), bg="#EFF6FF"))
            if st == "idle":
                w.append(btn("Check in", lambda: self.act("check-in")))
            if st == "working":
                w += [btn("Check out", lambda: self.act("check-out")),
                      btn("Start break", lambda: self.act("break-start"), bg="#475569")]
            if st == "on_break":
                w.append(btn("End break", lambda: self.act("break-end"), bg="#B45309"))
            if st == "done":
                w.append(comparison(a))
                if a["review"] == "Overtime":
                    w.append(card(L(f"Overtime recorded: {a['overtime_minutes']} min (HR review)", color="#B45309")))
                if a["needs_reason"]:
                    w.append(btn("Submit reason", lambda: self.app.open_regularize(a)))
        s = d["summary"]
        w.append(card(L("This month", "Subtitle1"),
                      L(f"[color={COLORS['Full Day']}]Full Day {s['Full Day']}[/color]   "
                        f"[color={COLORS['Half Day']}]Half Day {s['Half Day']}[/color]   "
                        f"[color={COLORS['Absent']}]Absent {s['Absent']}[/color]")))
        self.show(*w)


class HistoryScreen(Page):
    title = "Attendance history"
    month = date.today().replace(day=1)

    def shift(self, n):
        y, m = divmod(self.month.year * 12 + self.month.month - 1 + n, 12)
        HistoryScreen.month = date(y, m + 1, 1)
        self.refresh()

    def refresh(self):
        m = self.month.strftime("%Y-%m")
        self.app.run(lambda: self.app.api.get("/attendance/history/", month=m), self.render)

    def render(self, d):
        row = MDBoxLayout(size_hint_y=None, height=dp(44))
        row.add_widget(btn("◀", lambda: self.shift(-1), flat=True))
        row.add_widget(L(self.month.strftime("%B %Y"), "Subtitle1", halign="center"))
        row.add_widget(btn("▶", lambda: self.shift(1), flat=True))
        w = [row] + ([L("No records this month", color=MUTED)] if not d["items"] else [])
        for a in d["items"]:
            kids = [L(f"{nice_date(a['date'])} · [color={COLORS.get(a['classification'], INK)}]{a['classification']}[/color]",
                      "Subtitle1"),
                    L(f"{a['check_in'] or '--'} – {a['check_out'] or '--'} · {a['net']}", color=MUTED)]
            if a["review"] != "None":
                kids.append(L(f"Review: {a['review']} · Approval: {a['approval']}", "Caption", MUTED))
            if a["needs_reason"]:
                kids.append(btn("Regularize", lambda a=a: self.app.open_regularize(a), flat=True))
            w.append(card(*kids))
        self.show(*w)


class RequestsScreen(Page):
    title = "Requests"

    def refresh(self):
        self.app.run(lambda: self.app.api.get("/requests/"), self.render)

    def render(self, d):
        hr = self.app.api.user["role"] == "HR"
        w = []
        if d["awaiting"]:
            w.append(L("Awaiting your reason", "Subtitle1"))
        for a in d["awaiting"]:
            w.append(card(L(f"{nice_date(a['date'])} · {a['classification']}", "Subtitle1"),
                          L(f"{a['assigned']} assigned · {a['check_in']}–{a['check_out']}", "Caption", MUTED),
                          btn("Submit reason", lambda a=a: self.app.open_regularize(a), flat=True)))
        w.append(L("Requests for review" if hr else "My requests", "Subtitle1"))
        if not d["items"]:
            w.append(L("Nothing here yet", color=MUTED))
        for r in d["items"]:
            a = r["attendance"]
            who = r["employee"] + " · " if hr else ""
            kids = [L(f"{who}{nice_date(a['date'])}", "Subtitle1"),
                    L(f"[color={COLORS[r['status']]}]{r['status']}[/color] · {a['net']} · {a['classification']}"),
                    L(r["reason"], "Caption", MUTED)]
            if r["remarks"]:
                kids.append(L(f"HR: {r['remarks']}", "Caption", MUTED))
            if hr and r["status"] == "Pending":
                kids.append(btn("Review", lambda r=r: self.app.open_review(r), flat=True))
            w.append(card(*kids))
        self.show(*w)


class RegularizeScreen(Page):
    title, nav, item = "Regularize attendance", False, None

    def refresh(self):
        self.reason = MDTextField(hint_text="Reason for deviation", multiline=True)
        self.show(self.back("emp_home"), card(L("Shift deviation detected", "Subtitle1", "#B45309")),
                  comparison(self.item), self.reason, btn("Submit request", self.submit))

    def submit(self):
        ap = self.app
        ap.run(lambda: ap.api.post("/requests/", attendance=self.item["id"], reason=self.reason.text),
               lambda r: (toast("Request submitted"), ap.go("requests")))


class ReviewScreen(Page):
    title, nav, req = "Review request", False, None

    def refresh(self):
        r = self.req
        self.remarks = MDTextField(hint_text="HR remarks (required to reject)", multiline=True)
        self.show(self.back("requests"),
                  card(L(r["employee"], "Subtitle1"), L(f"{r['code']} · {r['department']}", color=MUTED),
                       L("Pending HR approval", "Caption", "#B45309")),
                  comparison(r["attendance"]), card(L("Employee reason", "Subtitle1"), L(r["reason"], color=MUTED)),
                  self.remarks, btn("Approve request", lambda: self.decide("Approved")),
                  btn("Reject request", lambda: self.decide("Rejected"), bg="#B91C1C"))

    def decide(self, dec):
        ap = self.app
        ap.run(lambda: ap.api.post(f"/requests/{self.req['id']}/decide/", decision=dec, remarks=self.remarks.text),
               lambda r: (toast(f"Request {dec.lower()}"), ap.go("requests")))


class ProfileScreen(Page):
    title = "Profile"

    def refresh(self):
        self.app.run(lambda: self.app.api.get("/notifications/"), self.render)

    def render(self, notes):
        u = self.app.api.user
        w = [card(L(u["name"], "H6"), L(f"{u['code']} · {u['department'] or u['role']}", color=MUTED),
                  L(u["email"], "Caption", MUTED)), L("Notifications", "Subtitle1")]
        w += [card(L(n["message"]), L(n["when"], "Caption", MUTED)) for n in notes] or [L("No notifications", color=MUTED)]
        w.append(btn("Log out", self.app.logout, bg="#475569"))
        self.show(*w)


class HRHome(Page):
    title = "HR Dashboard"

    def refresh(self):
        self.app.run(lambda: self.app.api.get("/dashboard/"), self.render)

    def render(self, d):
        p = d["pct"]
        self.show(
            card(L("Workforce overview", "Subtitle1"), L(f"Total employees: {d['total']}", color=MUTED),
                 L(f"Full Day: {d['full']}   Half Day: {d['half']}   Absent: {d['absent']}   Working now: {d['working']}",
                   color=MUTED)),
            card(L("Attendance overview (today)", "Subtitle1"),
                 L(f"Full Day {p['Full Day']}%   Half Day {p['Half Day']}%   Absent {p['Absent']}%", color=MUTED),
                 bg="#EFF6FF"),
            card(L("Pending requests", "Subtitle1"), L(f"{d['pending_requests']} awaiting your review", color="#92400E"),
                 bg="#FEF3C7"),
            btn("Assign shift", self.app.open_assign),
            card(L("Quick actions", "Subtitle1"), btn("Add employee", self.app.open_add_employee, flat=True),
                 btn("Reports & Excel export", lambda: self.app.go("reports"), flat=True)))


class StaffScreen(Page):
    title = "Employees"
    q = ""

    def refresh(self):
        self.app.run(lambda: self.app.api.get("/employees/", q=StaffScreen.q), self.render)

    def toggle(self, e):
        self.app.run(lambda: self.app.api.patch(f"/employees/{e['id']}/", active=not e["active"]),
                     lambda r: self.refresh())

    def render(self, d):
        self.search = MDTextField(hint_text="Search name or employee ID", text=StaffScreen.q)
        self.search.bind(on_text_validate=lambda *_: self.go_search())
        w = [self.search, btn("Search", self.go_search, flat=True)]
        for e in d["items"]:
            tag = "" if e["active"] else " · [color=#B91C1C]inactive[/color]"
            w.append(card(L(f"[b]{e['name']}[/b]   {e['shift']}"),
                          L(f"{e['code']} / {e['department']}{tag}", "Caption", MUTED),
                          btn("Deactivate" if e["active"] else "Activate", lambda e=e: self.toggle(e), flat=True)))
        w += [L(f"Showing {len(d['items'])} of {d['total']} employees", "Caption", MUTED),
              btn("+ Add employee", self.app.open_add_employee)]
        self.show(*w)

    def go_search(self):
        StaffScreen.q = self.search.text.strip()
        self.refresh()


class ShiftsScreen(Page):
    title = "Manage shifts"

    def refresh(self):
        self.app.run(lambda: self.app.api.get("/shifts/"), self.render)

    def render(self, rows):
        w = [card(L(s["name"], "Subtitle1"), L(f"{s['start']} – {s['end']}"),
                  L(f"{s['required_minutes'] // 60}h work · {s['break_minutes']}m break · "
                    f"{'Active' if s['active'] else 'Inactive'}", "Caption", MUTED)) for s in rows]
        self.show(*w, btn("Create shift", self.app.open_create_shift),
                  btn("Assign shift", self.app.open_assign, bg="#475569"))


class ReportsScreen(Page):
    title, nav = "Reports", False
    month = date.today().strftime("%Y-%m")

    def refresh(self):
        self.app.run(lambda: self.app.api.get("/reports/", month=ReportsScreen.month), self.render)

    def render(self, d):
        self.m = MDTextField(hint_text="Month (YYYY-MM)", text=d["month"])
        days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        wk = " / ".join(f"{n} {v}" for n, v in zip(days, d["weekly"]) if v)
        w = [self.back("hr_home"), self.m, btn("Load", self.load, flat=True),
             card(L(f"Attendance rate: {d['rate']}%   Late: {d['late']}", "Subtitle1"),
                  L(f"Present by weekday: {wk or '-'}", "Caption", MUTED))]
        for r in d["rows"]:
            w.append(card(L(f"[b]{r['name']}[/b]  {r['code']}"),
                          L(f"[color=#166534]Full {r['full']}[/color]   [color=#B45309]Half {r['half']}[/color]   "
                            f"[color=#B91C1C]Absent {r['absent']}[/color]")))
        w.append(btn("Export Excel report", self.export))
        self.show(*w)

    def load(self):
        ReportsScreen.month = self.m.text.strip()
        self.refresh()

    def export(self):
        ap, m = self.app, ReportsScreen.month

        def work():
            data = ap.api.download("/reports/export/", month=m)
            name = f"attendance_{m}.xlsx"
            try:  # Android: public Downloads folder
                from android.storage import primary_external_storage_path
                folder = os.path.join(primary_external_storage_path(), "Download")
                os.makedirs(folder, exist_ok=True)
                path = os.path.join(folder, name)
                open(path, "wb").write(data)
            except Exception:  # desktop / scoped-storage fallback
                path = os.path.join(ap.user_data_dir, name)
                open(path, "wb").write(data)
            return path

        ap.run(work, lambda p: toast(f"Saved: {p}"))


class FormScreen(Page):
    nav, spec = False, None

    def refresh(self):
        s, self.inputs, w = self.spec, {}, [self.back(self.spec["back"])]
        for f in s["fields"]:
            if f.get("choices"):
                inp = Spinner(text=f["choices"][0][0], values=[c[0] for c in f["choices"]],
                              size_hint_y=None, height=dp(48))
                w += [L(f["label"], "Caption", MUTED), inp]
            else:
                inp = MDTextField(hint_text=f["label"], text=f.get("default", ""), password=f.get("password", False))
                w.append(inp)
            self.inputs[f["key"]] = (inp, f)
        w.append(btn(s["submit"], self.submit))
        self.show(*w)

    def submit(self):
        vals = {k: (dict(f["choices"])[i.text] if f.get("choices") else i.text.strip())
                for k, (i, f) in self.inputs.items()}
        self.app.run(lambda: self.spec["call"](vals), lambda r: (toast("Saved"), self.app.go(self.spec["back"])))


class HRMSApp(MDApp):
    tabs = []

    def build(self):
        self.title = "HRMS"
        self.theme_cls.primary_palette, self.theme_cls.theme_style = "Blue", "Light"
        Window.softinput_mode = "below_target"
        self.api = Api(os.environ.get("HRMS_SERVER", "http://10.0.2.2:8000"))
        self.sm = MDScreenManager(transition=NoTransition())
        for cls, name in ((LoginScreen, "login"), (EmpHome, "emp_home"), (HistoryScreen, "history"),
                          (RequestsScreen, "requests"), (ProfileScreen, "profile"), (RegularizeScreen, "regularize"),
                          (ReviewScreen, "review"), (HRHome, "hr_home"), (StaffScreen, "staff"),
                          (ShiftsScreen, "shifts"), (ReportsScreen, "reports"), (FormScreen, "form")):
            self.sm.add_widget(cls(name=name))
        return self.sm

    def go(self, name): self.sm.current = name

    def run(self, fn, cb=None):
        """Run a network call off the UI thread; callbacks return on the Kivy thread."""
        def worker():
            try:
                res = fn()
            except Exception as e:
                msg = str(e)[:140]
                Clock.schedule_once(lambda dt: toast(msg))
                return
            if cb:
                Clock.schedule_once(lambda dt: cb(res))
        threading.Thread(target=worker, daemon=True).start()

    def on_login(self, u):
        hr = u["role"] == "HR"
        self.tabs = HR_TABS if hr else EMP_TABS
        self.go("hr_home" if hr else "emp_home")

    def logout(self):
        self.api.token, self.api.user, self.tabs = None, {}, []
        self.go("login")

    def open_regularize(self, a):
        self.sm.get_screen("regularize").item = a
        self.go("regularize")

    def open_review(self, r):
        self.sm.get_screen("review").req = r
        self.go("review")

    def open_form(self, spec):
        f = self.sm.get_screen("form")
        f.spec, f.title = spec, spec["title"]
        self.go("form")

    def open_add_employee(self):
        self.open_form(dict(
            title="Add employee", back="staff", submit="Create employee",
            fields=[dict(key="name", label="Full name"), dict(key="email", label="Email"),
                    dict(key="department", label="Department"),
                    dict(key="password", label="Temporary password (8+ chars)", password=True)],
            call=lambda v: self.api.post("/employees/", **v)))

    def open_create_shift(self):
        self.open_form(dict(
            title="Create shift", back="shifts", submit="Create shift",
            fields=[dict(key="name", label="Shift name"), dict(key="start", label="Start (HH:MM)", default="09:00"),
                    dict(key="end", label="End (HH:MM)", default="18:00"),
                    dict(key="break_minutes", label="Break minutes", default="60")],
            call=lambda v: self.api.post("/shifts/", **v)))

    def open_assign(self):
        def go(res):
            emps, shs = res
            self.open_form(dict(
                title="Assign shift", back="shifts", submit="Assign shift",
                fields=[dict(key="employee", label="Employee",
                             choices=[(f"{e['code']} · {e['name']}", e["id"]) for e in emps["items"] if e["active"]]),
                        dict(key="shift", label="Select shift",
                             choices=[(f"{s['name']} {s['start']}–{s['end']}", s["id"]) for s in shs if s["active"]]),
                        dict(key="start_date", label="From (YYYY-MM-DD)", default=date.today().isoformat()),
                        dict(key="end_date", label="To (YYYY-MM-DD)", default=f"{date.today().year}-12-31")],
                call=lambda v: self.api.post("/assignments/", **v)))
        self.run(lambda: (self.api.get("/employees/"), self.api.get("/shifts/")), go)


if __name__ == "__main__":
    HRMSApp().run()
