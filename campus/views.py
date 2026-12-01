import hashlib
import secrets
import time
from datetime import date, datetime, time as day_time, timedelta
from zoneinfo import ZoneInfo

from django.contrib import auth, messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Case, Count, Q, Value, When
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import account_email, ai, hooks
from .email_delivery import schedule_changed
from .forms import (
    Announcement,
    EventForm,
    ForgotPasswordForm,
    Login,
    ResetPasswordForm,
    Signup,
    StudentProfileForm,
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


def home(request, explore=False):
    now = timezone.now()
    week_end = (now + timedelta(days=7 - now.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    events = catalogue(request)
    category = request.GET.get("category", "").strip()
    if category:
        events = events.filter(category=category)
    from .email_content import timezone_context

    day = request.GET.get("day", "")
    try:
        on_day = date.fromisoformat(day)
    except ValueError:
        day = ""
    else:
        zone = ZoneInfo(timezone_context(request)["event_timezone"])
        start = datetime.combine(on_day, day_time.min, tzinfo=zone)
        if on_day < date.max:
            events = events.filter(
                starts_at__gte=start, starts_at__lt=start + timedelta(days=1)
            )
        else:
            events = events.none()
    sort = request.GET.get("sort", "")
    if sort == "trending":
        events = events.filter(cancelled=False, starts_at__gte=now).order_by(
            "-taken", "starts_at", "id"
        )
    elif sort == "upcoming":
        events = events.filter(cancelled=False, starts_at__gte=now)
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
        categories=Count("category", distinct=True),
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
            "spotlights": Event.objects.filter(cancelled=False, starts_at__gte=now)
            .defer("image_data")
            .annotate(
                music_feature=Case(
                    When(category__in=["Music", "Arts"], then=Value(0)),
                    default=Value(1),
                )
            )
            .order_by("music_feature", "starts_at", "id")[:5],
            "explore": explore,
            "sort": sort,
            "day": day,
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
    ip = (
        forwarded.split(",")[0].strip()
        if forwarded
        else request.META.get("REMOTE_ADDR", "")
    )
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


def _login_candidate(identifier):
    # Prefer the actual username, including case-sensitive legacy handles.
    users = User.objects
    exact = users.filter(username=identifier).first()
    if exact:
        return exact
    candidates = list(
        users.filter(Q(username__iexact=identifier) | Q(email__iexact=identifier))[:2]
    )
    return candidates[0] if len(candidates) == 1 else None


def account(request, mode, token=None):
    signup = mode == "signup"
    next_url = _safe_next(request)
    identity = account_email.verification_identity(token) if token else None
    if token and not identity:
        messages.error(
            request,
            "This verification link is invalid or expired. Sign in to request a fresh link.",
        )
        return redirect(
            reverse("login", query={"next": next_url} if next_url else None)
        )
    pending_user = None
    if identity:
        pending_user = (
            User.objects.filter(
                pk=identity[0],
                email=identity[1],
                is_active=False,
                profile__verification_requested_at__isnull=False,
            )
            .only("username")
            .first()
        )
        if not pending_user:
            messages.info(
                request,
                "This verification link is no longer needed or valid. Please log in.",
            )
            return redirect(
                reverse("login", query={"next": next_url} if next_url else None)
            )
    form = (Signup if signup else Login)(
        request.POST if request.method == "POST" else None,
        auto_id=f"{mode}_%s",
        initial={"email": pending_user.username} if pending_user else None,
    )
    if identity:
        form.fields["email"].disabled = True
    status_code = 200
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        if signup:
            try:
                with transaction.atomic():
                    user = User.objects.create_user(
                        username=d["username"],
                        email=d["email"],
                        first_name=d["name"],
                        password=d["password"],
                        is_active=False,
                    )
                    Profile.objects.create(
                        user=user,
                        department=d["department"],
                        year=d["year"],
                        age=d["age"],
                        verification_requested_at=timezone.now(),
                    )
            except IntegrityError:
                if not User.objects.filter(username__iexact=d["email"]).exists():
                    raise
                form.add_error("email", "An account with this email already exists.")
            else:
                if account_email.send_verification(user, next_url):
                    messages.success(request, account_email.CHECK_INBOX)
                else:
                    messages.error(
                        request,
                        "Your account was saved, but we could not send the verification email. Sign in again in one minute to retry.",
                    )
                return redirect(
                    reverse("login", query={"next": next_url} if next_url else None)
                )
        else:
            identifier = d["email"]
            rate_key = _login_rate_key(request, identifier.lower())
            if _check_login_rate(rate_key):
                form.add_error(
                    None,
                    "Too many failed login attempts. Please wait 5 minutes and try again.",
                )
                status_code = 429
            else:
                candidate = _login_candidate(identifier)
                pending_message = None
                if candidate and not candidate.is_active:
                    pending_message = account_email.pending_login(
                        candidate, d["password"], identity, next_url
                    )
                user = None
                if candidate and not pending_message:
                    user = auth.authenticate(
                        request, username=candidate.username, password=d["password"]
                    )
                if user:
                    _clear_login_failures(rate_key)
                    auth.login(request, user)
                    request.session.set_expiry(
                        60 * 60 * 24 * 30 if d["remember_me"] else 0
                    )
                    messages.success(
                        request, f"Logged in as {user.username}."
                    )
                    return redirect(
                        next_url
                        or ("organizer_dashboard" if user.is_staff else "dashboard")
                    )
                if pending_message:
                    form.add_error(None, pending_message)
                else:
                    _record_login_failure(rate_key)
                    form.add_error(
                        None, "Invalid email/username or password. Please try again."
                    )
    return render(
        request,
        "form.html",
        {
            "form": form,
            "title": "Create account"
            if signup
            else ("Verify email and log in" if identity else "Log in"),
            "mode": mode,
            "verifying": bool(identity),
            "next": next_url,
        },
        status=status_code,
    )


def forgot_password(request):
    form = ForgotPasswordForm(
        request.POST if request.method == "POST" else None, auto_id="recovery_%s"
    )
    submitted = request.method == "POST" and form.is_valid()
    if submitted:
        email = form.cleaned_data["email"]
        # Legacy accounts can store their only email in the username.
        matches = User.objects.filter(
            Q(email__iexact=email) | Q(email="", username__iexact=email)
        )
        with transaction.atomic():
            users = list(matches.select_for_update().order_by("pk")[:2])
            user = users[0] if len(users) == 1 else None
            now = timezone.now()
            raw = None
            if user and (
                user.is_active
                or Profile.objects.filter(
                    user=user, verification_requested_at__isnull=False
                ).exists()
            ):
                recent = PasswordResetToken.objects.filter(
                    user=user, used=False, expires__gt=now + timedelta(minutes=14)
                )
                if not recent.exists():
                    raw = secrets.token_urlsafe(32)
                    PasswordResetToken.objects.create(
                        user=user,
                        digest=hashlib.sha256(raw.encode()).hexdigest(),
                        expires=now + timedelta(minutes=15),
                    )
        if raw:
            account_email.send_link(
                user.email or user.username,
                "Reset your Campus Calendar password",
                "Use this single-use link within 15 minutes to reset your password:",
                reverse("reset_password", args=[raw]),
            )
    return render(
        request, "forgot_password.html", {"form": form, "submitted": submitted}
    )


def reset_password(request, token):
    digest = hashlib.sha256(token.encode()).hexdigest()
    now = timezone.now()
    record = (
        PasswordResetToken.objects.select_related("user").filter(digest=digest).first()
    )
    error_message = ""
    if not record:
        error_message = "This password reset link is invalid."
    elif record.used:
        error_message = (
            "This password reset link has already been used. Please request a new one."
        )
    elif record.expires <= now:
        error_message = (
            "This password reset link has expired. Please request a new one."
        )

    if error_message:
        return render(
            request,
            "reset_password.html",
            {"valid": False, "error_message": error_message},
        )

    form = ResetPasswordForm(
        request.POST if request.method == "POST" else None, auto_id="reset_%s"
    )
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = User.objects.select_for_update().get(pk=record.user_id)
            locked = (
                PasswordResetToken.objects.select_for_update()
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
            PasswordResetToken.objects.filter(user=user, used=False).update(used=True)
            # Setting a new password via the registered inbox also proves ownership.
            if Profile.objects.filter(
                user=user, verification_requested_at__isnull=False
            ).update(verification_requested_at=None):
                user.is_active = True
            user.set_password(form.cleaned_data["password"])
            user.save(update_fields=["password", "is_active"])
        messages.success(request, "Your password has been updated. You can now log in.")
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
    registration = Registration.objects.filter(
        event=event, student=request.user
    ).first()
    if not registration:
        messages.info(request, "You do not have an active registration for this event.")
        return redirect("detail", pk=pk)
    if request.GET.get("download") == "1":
        response = render(
            request,
            "pass_download.html",
            {"event": event, "registration": registration},
        )
        response["Content-Disposition"] = (
            f'attachment; filename="campus-pass-{registration.pk}.html"'
        )
        return response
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
        messages.error(
            request, "You do not have an active registration for this event."
        )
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

    context = dashboard_context(request.user)
    now = timezone.now()

    return render(
        request,
        "dashboard.html",
        {
            **context,
            "upcoming_count": sum(
                not seat.event.cancelled and seat.event.starts_at >= now
                for seat in context["seats"]
            ),
            "completed_count": sum(
                not seat.event.cancelled and seat.event.starts_at < now
                for seat in context["seats"]
            ),
            "recommendations": Event.objects.filter(cancelled=False, deadline__gt=now)
            .exclude(registrations__student=request.user)
            .defer("image_data")
            .order_by("starts_at")[:3],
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


@login_required
def profile(request, editing=False):
    record = Profile.objects.filter(user=request.user).first()
    initial = {
        "name": request.user.first_name,
        "department": getattr(record, "department", ""),
        "year": getattr(record, "year", None),
        "age": getattr(record, "age", None),
    }
    form = StudentProfileForm(
        request.POST if editing and request.method == "POST" else None,
        initial=initial,
        auto_id="profile_%s",
    )
    if editing and request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        with transaction.atomic():
            User.objects.filter(pk=request.user.pk).update(first_name=data["name"])
            Profile.objects.update_or_create(
                user=request.user,
                defaults={k: data[k] for k in ("department", "year", "age")},
            )
        messages.success(request, "Your profile has been updated.")
        return redirect("profile")
    return render(
        request, "profile.html", {"record": record, "form": form, "editing": editing}
    )


@login_required
def notifications(request):
    notices = (
        Notice.objects.filter(student=request.user)
        .select_related("event")
        .order_by("-created_at", "-pk")
    )
    return render(
        request,
        "notifications.html",
        {"page": Paginator(notices, 25).get_page(request.GET.get("page"))},
    )


@login_required
def students(request):
    staff(request)
    query = request.GET.get("q", "").strip()
    students = (
        User.objects.filter(is_staff=False)
        .select_related("profile")
        .annotate(bookings=Count("registration"))
    )
    if query:
        students = students.filter(
            Q(first_name__icontains=query)
            | Q(email__icontains=query)
            | Q(username__icontains=query)
        )
    return render(
        request,
        "students.html",
        {
            "page": Paginator(students.order_by("first_name", "pk"), 25).get_page(
                request.GET.get("page")
            ),
            "q": query,
        },
    )


def brand_asset(request, filename, mime):
    from pathlib import Path
    from django.http import FileResponse

    response = FileResponse(
        (Path(__file__).parent / "assets" / filename).open("rb"), content_type=mime
    )
    response["Cache-Control"] = "public, max-age=86400"
    return response


_CATEGORY_COVER_MAP = {
    "tech": "tech.jpg",
    "technology": "tech.jpg",
    "hackathon": "hackathon.jpg",
    "hackathons": "hackathon.jpg",
    "careers": "hackathon.jpg",
    "workshop": "workshop.jpg",
    "workshops": "workshop.jpg",
    "design": "workshop.jpg",
    "music": "music.jpg",
    "arts": "music.jpg",
    "cultural": "cultural.jpg",
    "dance": "cultural.jpg",
    "environment": "cultural.jpg",
    "sports": "sports.jpg",
    "games": "sports.jpg",
    "competition": "sports.jpg",
    "competitions": "sports.jpg",
    "seminar": "seminar.jpg",
    "seminars": "seminar.jpg",
    "academics": "seminar.jpg",
    "film": "social-fest.jpg",
    "socialfest": "social-fest.jpg",
    "social-fest": "social-fest.jpg",
    "social": "social-fest.jpg",
    "fest": "social-fest.jpg",
    "festivals": "social-fest.jpg",
}


def cover_asset(request, slug):
    from pathlib import Path
    from django.http import FileResponse

    filename = _CATEGORY_COVER_MAP.get(slug.lower(), "social-fest.jpg")
    path = Path(__file__).parent / "assets" / "covers" / filename
    response = FileResponse(path.open("rb"), content_type="image/jpeg")
    response["Cache-Control"] = "public, max-age=86400"
    return response
