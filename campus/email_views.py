import hmac
import os
import uuid
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, OuterRef, Q, Subquery
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST, require_http_methods

from . import email_delivery as delivery
from .email_content import message_for
from .models import EmailLog, EmailPreference, Event, Registration
from .views import staff


def dashboard_context(user):
    enabled = not EmailPreference.objects.filter(
        user=user, reminder_emails=False
    ).exists()
    logs = EmailLog.objects.filter(registration_id=OuterRef("pk"))
    seats = (
        Registration.objects.filter(student=user)
        .select_related("event")
        .annotate(
            confirmation=Subquery(
                logs.filter(type="confirmation").values("status")[:1]
            ),
            email_reminder=Subquery(
                logs.filter(
                    type="reminder", version=OuterRef("event__schedule_version")
                ).values("status")[:1]
            ),
        )
        .order_by("event__starts_at")
    )
    now = timezone.now()
    for seat in seats:
        seat.confirmation_status = seat.confirmation or "No email recorded"
        if seat.reminder_sent_at:
            seat.reminder_status = "Sent"
        elif seat.event.cancelled or seat.event.starts_at <= now:
            seat.reminder_status = "Closed"
        elif not enabled:
            seat.reminder_status = "Off"
        else:
            seat.reminder_status = seat.email_reminder or "Scheduled"
    return {"seats": seats, "reminders": enabled}


@login_required
@require_POST
def preferences(request):
    EmailPreference.objects.update_or_create(
        user=request.user, defaults={"reminder_emails": "reminders" in request.POST}
    )
    messages.success(request, "Your reminder preference was saved.")
    return redirect("dashboard")


@csrf_exempt
@require_POST
def cron(request):
    return _run_cron(request)


@csrf_exempt
@require_http_methods(["GET", "POST"])
def cron_reminders(request):
    return _run_cron(request)


def _run_cron(request):
    secret = os.environ.get("CRON_SECRET")
    header = request.headers.get("Authorization", "").encode()
    if not secret or not hmac.compare_digest(header, ("Bearer " + secret).encode()):
        return JsonResponse(
            {"data": None, "error": {"message": "Invalid scheduler credential."}},
            status=401,
        )
    with transaction.atomic():
        state = delivery.locked_state()
        now = timezone.now()
        if state.last_run and state.last_run > now - timedelta(seconds=30):
            return JsonResponse(
                {"error": {"message": "Try again in 30 seconds."}, "data": None},
                status=429,
                headers={"Retry-After": "30"},
            )
        state.last_run = now
        state.save(update_fields=["last_run"])
    return JsonResponse({"data": {"processed": delivery.run_batch()}, "error": None})


@login_required
def logs(request):
    staff(request)
    rows = EmailLog.objects.select_related("event").order_by("-id")
    event_id = request.GET.get("event", "")
    status = request.GET.get("status", "")
    if event_id.isdecimal():
        rows = rows.filter(event_id=event_id)
    counts = rows.aggregate(
        sent=Count("pk", filter=Q(status="sent")),
        failed=Count("pk", filter=Q(status="failed")),
    )
    if status in ("queued", "sent", "failed"):
        rows = rows.filter(status=status)
    page = Paginator(rows, 25).get_page(request.GET.get("page"))
    return render(
        request,
        "email_logs.html",
        dict(
            page=page,
            counts=counts,
            events=Event.objects.only("id", "title"),
            event_id=event_id,
            status=status,
        ),
    )


@login_required
@require_POST
def resend(request, pk):
    staff(request)
    rows = delivery.eligible(timezone.now()).filter(
        pk=pk, status="failed", claim__isnull=True
    )
    available = EmailLog.objects.filter(
        pk__in=rows.values("pk"), status="failed", claim__isnull=True
    )
    if available.update(
        status="queued", attempts=0, error_message="", due_at=timezone.now()
    ):
        messages.success(request, "Email queued for the next scheduler run.")
    else:
        messages.info(request, "This email is no longer eligible for resending.")
    return redirect("email_logs")


@login_required
@require_POST
def send_test(request):
    staff(request)
    event_id = request.POST.get("event", "")
    event = get_object_or_404(Event, pk=int(event_id) if event_id.isdecimal() else None)
    try:
        address = delivery.recipient(request.user)
        msg = message_for(
            "confirmation", event, request.user.first_name, address, uuid.uuid4()
        )
        msg.replace_header("Subject", "[Test] " + msg["Subject"])
        if not delivery.reserve_budget():
            messages.info(request, "The sending budget is paused. Try later.")
        else:
            delivery.submit(msg, lambda: None)
            messages.success(request, "SMTP accepted the test email to your account.")
    except Exception as exc:
        messages.error(
            request,
            f"Test email failed ({type(exc).__name__}). Check the sender settings and your account email.",
        )
    return redirect("email_logs")
