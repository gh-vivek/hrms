from django.urls import path
from . import views as v

urlpatterns = [
    path("auth/login/", v.login),
    path("attendance/today/", v.today),
    path("attendance/check-in/", v.check_in),
    path("attendance/check-out/", v.check_out),
    path("attendance/break-start/", v.break_start),
    path("attendance/break-end/", v.break_end),
    path("attendance/history/", v.history),
    path("requests/", v.requests_view),
    path("requests/<int:pk>/decide/", v.decide),
    path("employees/", v.employees),
    path("employees/<int:pk>/", v.employee_detail),
    path("shifts/", v.shifts),
    path("shifts/<int:pk>/", v.shift_detail),
    path("assignments/", v.assign_shift),
    path("dashboard/", v.dashboard),
    path("reports/", v.reports),
    path("reports/export/", v.export_excel),
    path("notifications/", v.notifications),
]
