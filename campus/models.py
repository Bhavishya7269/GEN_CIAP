from django.contrib.auth.models import User
from django.db import models
from django.db.models import F, Q


class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    department = models.CharField(max_length=100)
    year = models.PositiveSmallIntegerField()


class Event(models.Model):
    title = models.CharField(max_length=140)
    description = models.TextField(max_length=3000)
    starts_at = models.DateTimeField()
    deadline = models.DateTimeField()
    venue = models.CharField(max_length=160)
    category = models.CharField(max_length=60)
    capacity = models.PositiveIntegerField()
    cancelled = models.BooleanField(default=False)
    seed_slug = models.CharField(max_length=40, null=True, unique=True)
    # Cover image: image_url is a path (/events/{pk}/image.png) or external https:// URL.
    # image_data stores the raw image bytes as base64 (PNG or SVG). Empty = use template fallback.
    image_url = models.CharField(max_length=500, blank=True, default="")
    image_alt = models.CharField(max_length=300, blank=True, default="")
    image_data = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["starts_at", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(capacity__gte=1), name="positive_capacity"
            ),
            models.CheckConstraint(
                condition=Q(deadline__lte=F("starts_at")), name="deadline_before_start"
            ),
        ]


class Registration(models.Model):
    student = models.ForeignKey(User, on_delete=models.CASCADE)
    event = models.ForeignKey(
        Event, related_name="registrations", on_delete=models.PROTECT
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["student", "event"], name="one_seat_per_student"
            )
        ]


class Notice(models.Model):
    student = models.ForeignKey(User, on_delete=models.CASCADE)
    event = models.ForeignKey(Event, on_delete=models.PROTECT)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)


class ApiKey(models.Model):
    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    name = models.CharField(max_length=100)
    digest = models.CharField(max_length=64, unique=True)
    scopes = models.JSONField(default=list)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used = models.DateTimeField(null=True)
    window = models.BigIntegerField(default=0)
    calls = models.PositiveIntegerField(default=0)


class Subscription(models.Model):
    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    url = models.URLField()
    events = models.JSONField()
    active = models.BooleanField(default=True)


class Delivery(models.Model):
    subscription = models.ForeignKey(Subscription, on_delete=models.PROTECT)
    payload = models.JSONField()
    due = models.DateTimeField()
    attempts = models.PositiveIntegerField(default=0)
    state = models.CharField(max_length=12, default="pending")


class Attempt(models.Model):
    delivery = models.ForeignKey(Delivery, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    status = models.IntegerField(null=True)
    response = models.CharField(max_length=512, default="")
    elapsed_ms = models.PositiveIntegerField(default=0)


class Confirmation(models.Model):
    student = models.ForeignKey(User, on_delete=models.CASCADE)
    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    token = models.CharField(max_length=64, unique=True)
    expires = models.DateTimeField()


class Reminder(models.Model):
    registration = models.OneToOneField(Registration, on_delete=models.CASCADE)


class AiQuota(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    window = models.BigIntegerField(default=0)
    calls = models.PositiveIntegerField(default=0)


class PasswordResetToken(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    digest = models.CharField(max_length=64, unique=True)
    expires = models.DateTimeField()
    used = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
