from datetime import datetime, date
from django.contrib.auth.models import User
from django.db import models


class Department(models.Model):
    name = models.CharField(max_length=80, unique=True)
    def __str__(self): return self.name


class Employee(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="employee")
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=120)
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL)
    role = models.CharField(max_length=10, choices=[("HR", "HR"), ("EMPLOYEE", "Employee")], default="EMPLOYEE")
    active = models.BooleanField(default=True)
    def __str__(self): return f"{self.code} {self.name}"


class Shift(models.Model):
    name = models.CharField(max_length=60, unique=True)
    start = models.TimeField()
    end = models.TimeField()
    break_minutes = models.PositiveIntegerField(default=60)
    active = models.BooleanField(default=True)

    @property
    def required_minutes(self):
        s = datetime.combine(date.today(), self.start)
        e = datetime.combine(date.today(), self.end)
        return int((e - s).total_seconds() // 60) - self.break_minutes


class ShiftAssignment(models.Model):  # history kept; newest matching row wins
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="assignments")
    shift = models.ForeignKey(Shift, on_delete=models.PROTECT)
    start_date = models.DateField()
    end_date = models.DateField()


class Holiday(models.Model):
    date = models.DateField(unique=True)
    name = models.CharField(max_length=80)


class Attendance(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="attendance")
    assignment = models.ForeignKey(ShiftAssignment, null=True, on_delete=models.SET_NULL)
    date = models.DateField()
    check_in = models.DateTimeField(null=True, blank=True)    # original server timestamps, never edited
    check_out = models.DateTimeField(null=True, blank=True)
    net_minutes = models.PositiveIntegerField(default=0)
    classification = models.CharField(max_length=12, default="Pending")  # Full Day/Half Day/Absent/Incomplete/Pending
    credit = models.FloatField(null=True, blank=True)
    review = models.CharField(max_length=10, default="None")   # None/Required/Exception/Overtime
    approval = models.CharField(max_length=10, default="None") # None/Pending/Approved/Rejected (independent of class)
    overtime_minutes = models.PositiveIntegerField(default=0)
    noncompliant = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["employee", "date"], name="one_record_per_day")]


class BreakRecord(models.Model):
    attendance = models.ForeignKey(Attendance, on_delete=models.CASCADE, related_name="breaks")
    start = models.DateTimeField()
    end = models.DateTimeField(null=True, blank=True)


class RegularizationRequest(models.Model):
    attendance = models.OneToOneField(Attendance, on_delete=models.CASCADE, related_name="request")
    reviewer = models.ForeignKey(Employee, null=True, blank=True, on_delete=models.SET_NULL)
    reason = models.TextField()
    remarks = models.TextField(blank=True)
    decision = models.CharField(max_length=10, default="Pending")
    created = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)


class Notification(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    message = models.CharField(max_length=255)
    read = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)


class AuditLog(models.Model):
    actor = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=60)
    detail = models.TextField(blank=True)
    created = models.DateTimeField(auto_now_add=True)
