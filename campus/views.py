from datetime import timedelta

from django.contrib import auth, messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import ai, hooks
from .forms import Announcement, EventForm, Login, Signup
from .models import Event, Notice, Profile, Registration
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


def account(request, mode):
    signup = mode == "signup"
    form = (Signup if signup else Login)(
        request.POST if request.method == "POST" else None
    )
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
                form.add_error("email", "This email is already in use.")
            else:
                auth.login(request, user)
                return redirect("home")
        else:
            user = auth.authenticate(
                request, username=d["email"].lower(), password=d["password"]
            )
            if user:
                auth.login(request, user)
                return redirect("home")
            form.add_error(None, "Check your email and password.")
    return render(
        request,
        "form.html",
        {"form": form, "title": "Create account" if signup else "Log in"},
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
    event = get_object_or_404(Event, pk=pk)
    registration = Registration.objects.filter(event=event, student=request.user).first()
    if not registration:
        messages.info(request, "You do not have an active registration for this event.")
        return redirect("detail", pk=pk)
    taken = event.registrations.count()
    return render(
        request,
        "booked.html",
        {
            "event": event,
            "registration": registration,
            "taken": taken,
            "remaining": max(0, event.capacity - taken),
        },
    )


@login_required
def dashboard(request):
    return render(
        request,
        "dashboard.html",
        {
            "seats": Registration.objects.filter(student=request.user)
            .select_related("event")
            .order_by("event__starts_at"),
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
    staff(request)
    event = locked_event(pk) if pk else None
    if event and event.cancelled:
        messages.error(request, "This event has been cancelled.")
        return redirect("detail", pk=pk)
    form = EventForm(request.POST if request.method == "POST" else None, instance=event)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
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
