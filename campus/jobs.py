import hmac
import os
import time
from datetime import timedelta

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from . import ai, hooks
from .models import Confirmation, Delivery, Notice, Registration, Reminder


def maintain():
    deadline = time.monotonic() + 42
    now = timezone.now()
    Confirmation.objects.filter(expires__lte=now).delete()
    pending = Delivery.objects.filter(
        state="pending", due__lte=now, subscription__active=True
    ).order_by("due")
    for pk in list(pending.values_list("pk", flat=True)[:15]):
        hooks.deliver(pk)
        if time.monotonic() > deadline:
            break
    seats = Registration.objects.filter(
        event__cancelled=False,
        event__starts_at__gt=now,
        event__starts_at__lte=now + timedelta(hours=26),
        reminder__isnull=True,
    )
    for event_id in list(
        seats.order_by("event_id").values_list("event_id", flat=True).distinct()[:50]
    ):
        if time.monotonic() > deadline:
            break
        from .services import locked_event

        with transaction.atomic():
            event = locked_event(event_id)
            recipients = list(seats.filter(event_id=event_id))
            if recipients:
                msg = ai.notice("reminder", event)
                Notice.objects.bulk_create(
                    [
                        Notice(student_id=s.student_id, event=event, message=msg)
                        for s in recipients
                    ]
                )
                Reminder.objects.bulk_create(
                    [Reminder(registration=s) for s in recipients]
                )


@require_GET
def scheduled(request):
    secret = os.getenv("CRON_SECRET")
    if not secret or not hmac.compare_digest(
        request.headers.get("Authorization", "").encode(), ("Bearer " + secret).encode()
    ):
        return JsonResponse(
            {"data": None, "error": {"message": "Invalid scheduler credential."}},
            status=401,
        )
    maintain()
    return JsonResponse({"data": {"completed": True}, "error": None})
