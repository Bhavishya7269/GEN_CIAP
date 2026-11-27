import hashlib
import os
import secrets
import time
from datetime import timedelta
from urllib.parse import quote

from django.contrib import auth, messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import ai, hooks
from .email_delivery import schedule_changed
from .forms import (
    Announcement,
    EventForm,
    ForgotPasswordForm,
    Login,
    ResetPasswordForm,
    Signup,
)
from .models import Event, Notice, PasswordResetToken, Profile, Registration
from .services import Conflict, broadcast, change_seat, locked_event


def catalogue(request):
    query = request.GET.get("q", "").strip()
    events = Event.objects.annotate(taken=Count("registrations"))
    if query:
        events = events.filter(
            Q(title__icontains=query)
            | Q(description__icontains=query)
            | Q(category__icontains=query)
            | Q(venue__icontains=query)
        )
    return events.order_by("starts_at", "id")


def home(request):
    now = timezone.now()
    week_end = (now + timedelta(days=7 - now.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    events = catalogue(request)
    category = request.GET.get("category", "").strip()
    if category:
        events = events.filter(category=category)
    page = Paginator(events, 12).get_page(request.GET.get("page"))
    for event in page:
        event.remaining = max(0, event.capacity - event.taken)
        if event.cancelled:
            event.availability = "Cancelled"
        elif event.deadline <= now or event.starts_at <= now:
            event.availability = "Closed"
        elif not event.remaining:
            event.availability = "Full"
        elif event.remaining * 5 <= event.capacity:
            event.availability = "Filling fast"
        else:
            event.availability = "Open"

    stats = Event.objects.aggregate(
        total=Count("id", distinct=True),
        registrations=Count("registrations"),
        this_week=Count(
            "id",
            distinct=True,
            filter=Q(cancelled=False, starts_at__gte=now, starts_at__lt=week_end),
        ),
    )
    return render(
        request,
        "home.html",
        {
            "page": page,
            "q": request.GET.get("q", ""),
            "category": category,
            "categories": Event.objects.order_by("category")
            .values_list("category", flat=True)
            .distinct(),
            "featured": Event.objects.filter(cancelled=False, starts_at__gte=now)
            .order_by("starts_at", "id")
            .first(),
            "registered_ids": set(
                request.user.registration_set.filter(
                    event__in=page.object_list
                ).values_list("event_id", flat=True)
            )
            if request.user.is_authenticated
            else set(),
            "stats": stats,
        },
    )


def detail(request, pk):
    event = get_object_or_404(Event, pk=pk)
    registered = (
        request.user.is_authenticated
        and event.registrations.filter(student=request.user).exists()
    )
    return render(
        request,
        "detail.html",
        {
            "event": event,
            "registered": registered,
            "taken": event.registrations.count(),
            "now": timezone.now(),
        },
    )


def _safe_next(request):
    candidate = (request.POST.get("next") or request.GET.get("next") or "").strip()
    if candidate and url_has_allowed_host_and_scheme(
        candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidate
    return ""


def _login_rate_key(request, identifier):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    ip = forwarded.split(",")[0].strip() if forwarded else request.META.get("REMOTE_ADDR", "")
    return hashlib.sha256(f"{ip}:{identifier}".encode()).hexdigest()


def _check_login_rate(key):
    from .models import LoginAttempt

    window = int(time.time()) // 300
    row = LoginAttempt.objects.filter(key=key).first()
    return bool(row and row.window == window and row.attempts >= 5)


def _record_login_failure(key):
    from .models import LoginAttempt

    window = int(time.time()) // 300
    with transaction.atomic():
        row, _ = LoginAttempt.objects.select_for_update().get_or_create(key=key)
        if row.window != window:
            row.window, row.attempts = window, 1
        else:
            row.attempts += 1
        row.save(update_fields=["window", "attempts"])


def _clear_login_failures(key):
    from .models import LoginAttempt

    LoginAttempt.objects.filter(key=key).delete()


def account(request, mode):
    signup = mode == "signup"
    next_url = _safe_next(request)
    form = (Signup if signup else Login)(
        request.POST if request.method == "POST" else None
    )
    status_code = 200
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        if signup:
            try:
                with transaction.atomic():
                    user = User.objects.create_user(
                        username=d["email"],
                        email=d["email"],
                        first_name=d["name"],
                        password=d["password"],
                    )
                    Profile.objects.create(
                        user=user, department=d["department"], year=d["year"]
                    )
            except IntegrityError:
                form.add_error("email", "An account with this email already exists.")
            else:
                messages.success(
                    request,
                    "Account created! Please log in with your email and password.",
                )
                login_url = reverse("login")
                if next_url:
                    login_url += f"?next={quote(next_url)}"
                return redirect(login_url)
        else:
            raw_identifier = d["email"].strip().lower()
            rate_key = _login_rate_key(request, raw_identifier)
            if _check_login_rate(rate_key):
                form.add_error(
                    None,
                    "Too many failed login attempts. Please wait 5 minutes and try again.",
                )
                status_code = 429
            else:
                candidate = User.objects.filter(
                    Q(username__iexact=raw_identifier) | Q(email__iexact=raw_identifier)
                ).first()
                user = (
                    auth.authenticate(
                        request, username=candidate.username, password=d["password"]
                    )
                    if candidate
                    else None
                )
                if user:
                    _clear_login_failures(rate_key)
                    auth.login(request, user)
                    if d.get("remember_me"):
                        request.session.set_expiry(60 * 60 * 24 * 30)
                    else:
                        request.session.set_expiry(0)
                    messages.success(
                        request,
                        f"Logged in as {user.email or user.username}.",
                    )
                    if next_url:
                        return redirect(next_url)
                    return redirect(
                        "organizer_dashboard" if user.is_staff else "dashboard"
                    )
                _record_login_failure(rate_key)
                form.add_error(
                    None, "Invalid email/username or password. Please try again."
                )
    return render(
        request,
        "form.html",
        {
            "form": form,
            "title": "Create account" if signup else "Log in",
            "mode": mode,
            "next": next_url,
        },
        status=status_code,
    )


def forgot_password(request):
    form = ForgotPasswordForm(request.POST if request.method == "POST" else None)
    submitted = False
    demo_reset_url = ""
    email_sent = False
    if request.method == "POST" and form.is_valid():
        submitted = True
        email = form.cleaned_data["email"].strip().lower()
        user = User.objects.filter(Q(username=email) | Q(email__iexact=email)).first()
        if user and user.is_active:
            raw = secrets.token_urlsafe(32)
            digest = hashlib.sha256(raw.encode()).hexdigest()
            with transaction.atomic():
                PasswordResetToken.objects.filter(user=user, used=False).update(
                    used=True
                )
                PasswordResetToken.objects.create(
                    user=user,
                    digest=digest,
                    expires=timezone.now() + timedelta(minutes=15),
                )
            reset_path = reverse("reset_password", args=[raw])
            full_reset_url = request.build_absolute_uri(reset_path)
            mail_ready = bool(os.getenv("EMAIL_FROM_ADDRESS")) and (
                bool(os.getenv("RESEND_API_KEY") or os.getenv("EMAIL_API_KEY"))
                or all(os.getenv(k) for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASS"))
            )
            if mail_ready:
                try:
                    from email.message import EmailMessage
                    from .email_delivery import submit

                    msg = EmailMessage()
                    msg["Subject"] = "Reset your Campus Calendar password"
                    msg["From"] = os.environ["EMAIL_FROM_ADDRESS"]
                    msg["To"] = user.email or email
                    msg.set_content(
                        f"Use this single-use link within 15 minutes to reset your password:\n{full_reset_url}"
                    )
                    submit(msg, lambda: None)
                    email_sent = True
                except Exception:
                    demo_reset_url = reset_path
            elif os.getenv("EMAIL_HOST"):
                try:
                    send_mail(
                        "Reset your Campus Calendar password",
                        f"Use this single-use link within 15 minutes to reset your password:\n{full_reset_url}",
                        os.getenv("DEFAULT_FROM_EMAIL", "noreply@campus.local"),
                        [user.email or email],
                    )
                    email_sent = True
                except OSError:
                    demo_reset_url = reset_path
            else:
                demo_reset_url = reset_path
    return render(
        request,
        "forgot_password.html",
        {
            "form": form,
            "submitted": submitted,
            "email_sent": email_sent,
            "demo_reset_url": demo_reset_url,
        },
    )


def reset_password(request, token):
    digest = hashlib.sha256(token.encode()).hexdigest()
    now = timezone.now()
    record = PasswordResetToken.objects.select_related("user").filter(digest=digest).first()
    error_message = ""
    if not record:
        error_message = "This password reset link is invalid."
    elif record.used:
        error_message = "This password reset link has already been used. Please request a new one."
    elif record.expires <= now:
        error_message = "This password reset link has expired. Please request a new one."

    if error_message:
        return render(
            request,
            "reset_password.html",
            {"valid": False, "error_message": error_message},
        )

    form = ResetPasswordForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            locked = (
                PasswordResetToken.objects.select_for_update()
                .select_related("user")
                .filter(digest=digest, used=False, expires__gt=timezone.now())
                .first()
            )
            if not locked:
                return render(
                    request,
                    "reset_password.html",
                    {
                        "valid": False,
                        "error_message": "This password reset link has expired or was already used.",
                    },
                )
            locked.used = True
            locked.save(update_fields=["used"])
            user = locked.user
            user.set_password(form.cleaned_data["password"])
            user.save(update_fields=["password"])
        messages.success(
            request, "Your password has been updated. You can now log in."
        )
        return redirect("login")

    return render(
        request,
        "reset_password.html",
        {"valid": True, "form": form},
    )


@require_POST
def logout(request):
    auth.logout(request)
    return redirect("home")


@login_required
@require_POST
def seat(request, pk, cancel=False):
    try:
        change_seat(pk, request.user, cancel)
        if not cancel:
            messages.success(request, "Your seat is confirmed.")
            return redirect("booked", pk=pk)
        messages.success(request, "Registration cancelled.")
    except Conflict as error:
        messages.error(request, str(error))
    return redirect("detail", pk=pk)


@login_required
def booked(request, pk):
    from .email_delivery import recipient
    from .models import EmailLog

    event = get_object_or_404(Event, pk=pk)
    registration = Registration.objects.filter(event=event, student=request.user).first()
    if not registration:
        messages.info(request, "You do not have an active registration for this event.")
        return redirect("detail", pk=pk)
    taken = event.registrations.count()
    confirmation_log = (
        EmailLog.objects.filter(registration=registration, type="confirmation")
        .order_by("-id")
        .first()
    )
    return render(
        request,
        "booked.html",
        {
            "event": event,
            "registration": registration,
            "taken": taken,
            "remaining": max(0, event.capacity - taken),
            "user_email": recipient(request.user),
            "confirmation_log": confirmation_log,
        },
    )


@login_required
@require_POST
def retry_confirmation_email(request, pk):
    from .email_delivery import dispatch, new_log
    from .models import EmailLog

    event = get_object_or_404(Event, pk=pk)
    registration = Registration.objects.filter(
        event=event, student=request.user
    ).first()
    if not registration:
        messages.error(request, "You do not have an active registration for this event.")
        return redirect("detail", pk=pk)
    row = (
        EmailLog.objects.filter(registration=registration, type="confirmation")
        .order_by("-id")
        .first()
    )
    if row and row.status == "sent":
        messages.info(request, "Your confirmation email was already sent.")
        return redirect("booked", pk=pk)
    if not row:
        row = new_log(registration, event, "confirmation")
        row.save()
    else:
        EmailLog.objects.filter(pk=row.pk).update(
            status="queued",
            attempts=0,
            due_at=timezone.now(),
            claim=None,
            claimed_at=None,
            error_message="",
        )
    dispatch(row.pk)
    row.refresh_from_db()
    if row.status == "sent":
        messages.success(request, "Confirmation email sent!")
    else:
        messages.warning(
            request,
            "We still couldn't reach the mail server. Your booking remains confirmed.",
        )
    return redirect("booked", pk=pk)


@login_required
def dashboard(request):
    from .email_views import dashboard_context

    return render(
        request,
        "dashboard.html",
        {
            **dashboard_context(request.user),
            "notices": Notice.objects.filter(student=request.user).order_by(
                "-created_at", "-id"
            ),
        },
    )


def staff(request):
    if not request.user.is_staff:
        raise PermissionDenied


@login_required
def organizer_dashboard(request):
    staff(request)
    now = timezone.now()
    events = list(
        Event.objects.annotate(taken=Count("registrations")).order_by("starts_at", "id")
    )
    total_capacity = 0
    total_registrations = 0
    active_events = 0
    cancelled_events = 0
    for event in events:
        event.remaining = max(0, event.capacity - event.taken)
        total_capacity += event.capacity
        total_registrations += event.taken
        if event.cancelled:
            cancelled_events += 1
            event.availability = "Cancelled"
        elif event.deadline <= now or event.starts_at <= now:
            event.availability = "Closed"
        elif not event.remaining:
            active_events += 1
            event.availability = "Full"
        elif event.remaining * 5 <= event.capacity:
            active_events += 1
            event.availability = "Filling fast"
        else:
            active_events += 1
            event.availability = "Open"
    utilization = (
        round((total_registrations / total_capacity) * 100) if total_capacity else 0
    )
    return render(
        request,
        "organizer_dashboard.html",
        {
            "events": events,
            "stats": {
                "total_events": len(events),
                "active_events": active_events,
                "cancelled_events": cancelled_events,
                "total_registrations": total_registrations,
                "utilization": utilization,
            },
        },
    )


@login_required
@transaction.atomic
def edit(request, pk=None):
    from .event_themes import OFFICIAL_CATEGORIES, generate_category_svg_bytes
    from .image_storage import ensure_event_image, store_event_image

    staff(request)
    event = locked_event(pk) if pk else None
    if event and event.cancelled:
        messages.error(request, "This event has been cancelled.")
        return redirect("detail", pk=pk)
    previous_start = event.starts_at if event else None
    previous_category = event.category if event else None
    form = EventForm(
        request.POST if request.method == "POST" else None,
        request.FILES if request.method == "POST" else None,
        instance=event,
    )
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        upload = request.FILES.get("cover_upload")
        if upload:
            allowed_types = {"image/png", "image/jpeg", "image/webp", "image/svg+xml"}
            if upload.content_type in allowed_types and upload.size <= 2 * 1024 * 1024:
                store_event_image(
                    saved, upload.read(), upload.content_type, source="uploaded"
                )
            else:
                messages.warning(
                    request,
                    "Uploaded image skipped (must be PNG, JPEG, WebP, or SVG under 2 MB).",
                )
        elif (
            previous_category
            and saved.category != previous_category
            and saved.image_source == "fallback"
        ):
            svg = generate_category_svg_bytes(saved.category, saved.title)
            store_event_image(saved, svg, "image/svg+xml", source="fallback")
        ensure_event_image(saved)
        if pk:
            schedule_changed(saved, previous_start)
        if event and form.has_changed():
            broadcast(saved, ai.notice("update", saved))
        hooks.publish("event.updated" if pk else "event.created", saved)
        return redirect("detail", pk=saved.pk)
    return render(
        request,
        "form.html",
        {
            "form": form,
            "title": "Edit event" if pk else "Create event",
            "event_pk": pk,
            "event_image_url": event.image_url if event else "",
            "event_image_source": event.image_source if event else "fallback",
            "event_category": event.category if event else "",
            "official_categories": OFFICIAL_CATEGORIES,
        },
    )


@login_required
@require_POST
@transaction.atomic
def cancel_event(request, pk):
    staff(request)
    event = locked_event(pk)
    if not event.cancelled:
        event.cancelled = True
        event.save(update_fields=["cancelled"])
        broadcast(event, ai.notice("cancellation", event))
        schedule_changed(event, event.starts_at)
        hooks.publish("event.cancelled", event)
    return redirect("detail", pk=pk)


@login_required
@transaction.atomic
def roster(request, pk):
    staff(request)
    event = locked_event(pk)
    form = Announcement(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        broadcast(event, f"{event.title}: {form.cleaned_data['message']}")
        messages.success(request, "Announcement sent to registered students.")
        return redirect("roster", pk=pk)
    return render(
        request,
        "roster.html",
        {
            "event": event,
            "seats": event.registrations.select_related("student"),
            "form": form,
        },
    )


@login_required
def assistant(request):
    return render(request, "assistant.html")


@login_required
def integrations(request):
    staff(request)
    from .rest import SCOPES

    return render(
        request, "integrations.html", {"scopes": SCOPES, "topics": hooks.TOPICS}
    )
