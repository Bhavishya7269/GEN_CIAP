import hashlib
import secrets
import time

from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.authentication import BaseAuthentication, SessionAuthentication
from rest_framework.exceptions import (
    APIException,
    AuthenticationFailed,
    PermissionDenied,
    Throttled,
)
from rest_framework.response import Response
from rest_framework.views import APIView, exception_handler

from . import ai, hooks
from .api import serialize
from .forms import EventForm
from .models import AiQuota, ApiKey, Attempt, Event, Notice, Subscription
from .services import Conflict, broadcast, change_seat, locked_event
from .views import catalogue

SCOPES = (
    "events:read",
    "events:write",
    "registration:write",
    "registration:read",
    "registrants:read",
    "notices:read",
    "hooks:manage",
    "ai:description",
)


class Invalid(APIException):
    status_code = 422


def errors(exc, context):
    if isinstance(exc, Conflict):
        return Response({"data": None, "error": {"message": str(exc)}}, status=409)
    response = exception_handler(exc, context)
    if response is None:
        import logging

        logging.getLogger(__name__).exception("API request failed")
        return Response(
            {"data": None, "error": {"message": "Internal server error."}}, status=500
        )
    response.data = {
        "data": None,
        "error": {"message": response.data.get("detail", response.data)},
    }
    return response


def ok(data, status=200, **extra):
    return Response({"data": data, "error": None, **extra}, status=status)


def page(request, query, convert):
    try:
        number = int(request.query_params.get("page", "1"))
        if number < 1:
            raise ValueError
    except ValueError:
        raise Invalid("page must be a positive integer.")
    pages = Paginator(query, 12)
    if number > pages.num_pages:
        from django.http import Http404

        raise Http404
    return ok(
        [convert(x) for x in pages.page(number)],
        meta={"page": number, "pages": pages.num_pages, "total": pages.count},
    )


def digest(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def quota(row, limit):
    window = int(time.time()) // 60
    if row.window != window:
        row.window, row.calls = window, 0
    if row.calls >= limit:
        raise Throttled(wait=60 - int(time.time()) % 60)
    row.calls += 1


class KeyAuth(BaseAuthentication):
    def authenticate_header(self, request):
        return "X-API-Key"

    def authenticate(self, request):
        if "X-API-Key" not in request.headers:
            return None
        with transaction.atomic():
            key = (
                ApiKey.objects.select_for_update()
                .select_related("owner")
                .filter(
                    digest=digest(request.headers["X-API-Key"]),
                    active=True,
                    owner__is_active=True,
                    owner__is_staff=True,
                )
                .first()
            )
            if not key:
                raise AuthenticationFailed("Invalid or revoked API key.")
            quota(key, 60)
            key.last_used = timezone.now()
            key.save(update_fields=["last_used", "window", "calls"])
        return key.owner, key


class Endpoint(APIView):
    authentication_classes = [KeyAuth, SessionAuthentication]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if (
            request.content_type.split(";")[0] == "application/json"
            and request.method in ("POST", "PATCH", "PUT")
            and not isinstance(request.data, dict)
        ):
            raise Invalid("Provide a JSON object.")


def access(req, scope=None, staff=False, session=False, public=False):
    if isinstance(req.auth, ApiKey):
        if session or scope not in req.auth.scopes:
            raise PermissionDenied("Insufficient scope.")
    elif not req.user.is_authenticated and not public:
        raise AuthenticationFailed("Authentication required.")
    if staff and not req.user.is_staff:
        raise PermissionDenied("Organizer access required.")


def string(data, key, limit):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise Invalid(f"Provide {key} (1–{limit} characters).")
    return value.strip()


def choices(data, key, allowed):
    value = data.get(key)
    if (
        not isinstance(value, list)
        or not value
        or any(not isinstance(x, str) or x not in allowed for x in value)
    ):
        raise Invalid(f"Select valid {key}.")
    return list(dict.fromkeys(value))


class Health(Endpoint):
    def get(self, r):
        Event.objects.exists()
        return ok({"status": "ok"})


class Events(Endpoint):
    def get(self, r, pk=None):
        access(r, "events:read", public=True)
        if pk is None:
            return page(r, catalogue(r), serialize)
        return ok(serialize(get_object_or_404(Event, pk=pk)))

    @transaction.atomic
    def save_event(self, r, pk=None):
        access(r, "events:write", staff=True)
        event = locked_event(pk) if pk else None
        if event and event.cancelled:
            raise Conflict("Event is cancelled.")
        allowed = EventForm.Meta.fields
        if set(r.data) - set(allowed):
            raise Invalid("Unknown event fields.")
        data = (
            {k: getattr(event, k) for k in allowed}
            if event and r.method == "PATCH"
            else {}
        )
        data.update(r.data)
        form = EventForm(data, instance=event)
        if not form.is_valid():
            raise Invalid(form.errors.get_json_data())
        event = form.save()
        if pk:
            broadcast(event, ai.notice("update", event))
        hooks.publish("event.updated" if pk else "event.created", event)
        return ok(serialize(event), 200 if pk else 201)

    @transaction.atomic
    def remove(self, r, pk):
        access(r, "events:write", staff=True)
        event = locked_event(pk)
        if not event.cancelled:
            event.cancelled = True
            event.save(update_fields=["cancelled"])
            broadcast(event, ai.notice("cancellation", event))
            hooks.publish("event.cancelled", event)
        return Response(status=204)


class EventList(Events):
    post = Events.save_event


class EventDetail(Events):
    patch = put = Events.save_event
    delete = Events.remove


class Seat(Endpoint):
    def post(self, r, pk):
        access(r, "registration:write")
        change_seat(pk, r.user)
        return ok({"event_id": pk, "registered": True}, 201)

    def delete(self, r, pk):
        access(r, "registration:write")
        change_seat(pk, r.user, True)
        return Response(status=204)


class Mine(Endpoint):
    def get(self, r):
        access(r, "registration:read")
        return page(r, Event.objects.filter(registrations__student=r.user), serialize)


class Notifications(Endpoint):
    def get(self, r):
        access(r, "notices:read")
        return page(
            r,
            Notice.objects.filter(student=r.user)
            .order_by("-id")
            .values("id", "event_id", "message", "created_at"),
            dict,
        )


class Registrants(Endpoint):
    def get(self, r, pk):
        access(r, "registrants:read", staff=True)
        event = get_object_or_404(Event, pk=pk)
        return page(
            r,
            event.registrations.select_related("student").order_by("id"),
            lambda s: dict(
                id=s.student_id, name=s.student.first_name, email=s.student.email
            ),
        )


class Announce(Endpoint):
    @transaction.atomic
    def post(self, r, pk):
        access(r, "events:write", staff=True)
        event = locked_event(pk)
        broadcast(event, f"{event.title}: {string(r.data, 'message', 1000)}")
        return ok({"sent": event.registrations.count()})


def key_info(key):
    return dict(
        id=key.pk,
        name=key.name,
        scopes=key.scopes,
        status="active" if key.active else "revoked",
        created_at=key.created_at,
        last_used=key.last_used,
    )


class Keys(Endpoint):
    def get(self, r):
        access(r, staff=True, session=True)
        return page(r, ApiKey.objects.all().order_by("-id"), key_info)

    def post(self, r):
        access(r, staff=True, session=True)
        raw = "camp_" + secrets.token_urlsafe(32)
        key = ApiKey.objects.create(
            owner=r.user,
            name=string(r.data, "name", 100),
            scopes=choices(r.data, "scopes", SCOPES),
            digest=digest(raw),
        )
        return ok(dict(key_info(key), key=raw), 201)


class Revoke(Endpoint):
    def delete(self, r, pk):
        access(r, staff=True, session=True)
        key = get_object_or_404(ApiKey, pk=pk)
        ApiKey.objects.filter(pk=key.pk).update(active=False)
        return Response(status=204)


class Rotate(Endpoint):
    @transaction.atomic
    def post(self, r, pk):
        access(r, staff=True, session=True)
        key = get_object_or_404(ApiKey.objects.select_for_update(), pk=pk)
        if not key.active:
            raise Conflict("This key has been revoked.")
        raw = "camp_" + secrets.token_urlsafe(32)
        key.digest = digest(raw)
        key.save(update_fields=["digest"])
        return ok(dict(key_info(key), key=raw))


def sub_info(sub):
    return dict(id=sub.pk, url=sub.url, events=sub.events)


class Hooks(Endpoint):
    def get(self, r):
        access(r, "hooks:manage", staff=True)
        return page(
            r,
            Subscription.objects.filter(owner=r.user, active=True).order_by("id"),
            sub_info,
        )

    def post(self, r):
        access(r, "hooks:manage", staff=True)
        url = string(r.data, "url", 200)
        try:
            hooks.destination(url)
        except ValueError as exc:
            raise Invalid(str(exc))
        sub = Subscription.objects.create(
            owner=r.user, url=url, events=choices(r.data, "events", hooks.TOPICS)
        )
        return ok(dict(sub_info(sub), signing_secret=hooks.secret(sub.pk)), 201)


def subscription(r, pk):
    access(r, "hooks:manage", staff=True)
    return get_object_or_404(Subscription, pk=pk, owner=r.user, active=True)


class HookDetail(Endpoint):
    def delete(self, r, pk):
        sub = subscription(r, pk)
        sub.active = False
        sub.save(update_fields=["active"])
        return Response(status=204)


class HookTest(Endpoint):
    def post(self, r, pk):
        row = hooks.enqueue(subscription(r, pk), "webhook.test", {"test": True})
        hooks.deliver(row.pk)
        row.refresh_from_db()
        return ok({"delivery_id": row.pk, "state": row.state}, 201)


class Logs(Endpoint):
    def get(self, r, pk):
        sub = subscription(r, pk)
        rows = (
            Attempt.objects.filter(delivery__subscription=sub)
            .order_by("-id")
            .values(
                "delivery_id",
                "delivery__state",
                "status",
                "response",
                "elapsed_ms",
                "created_at",
            )
        )
        return page(r, rows, dict)


def ai_limit(user):
    with transaction.atomic():
        row, _ = AiQuota.objects.select_for_update().get_or_create(user=user)
        quota(row, 12)
        row.save()


class Chat(Endpoint):
    def post(self, r):
        access(r, session=True)
        ai_limit(r.user)
        if "confirmation" in r.data:
            if (
                set(r.data) != {"confirmation", "confirm"}
                or r.data.get("confirm") is not True
            ):
                raise Invalid("Explicit confirmation required.")
            return ok(ai.confirm(r.user, string(r.data, "confirmation", 64)))
        if set(r.data) != {"message"}:
            raise Invalid("Provide a message only.")
        return ok(ai.chat(r.user, string(r.data, "message", 800)))


class Description(Endpoint):
    def post(self, r):
        access(r, "ai:description", staff=True)
        ai_limit(r.user)
        return ok(ai.draft(string(r.data, "keywords", 500)))


class GenerateImage(Endpoint):
    """
    POST /api/v1/events/{id}/generate-image/
    Generate and store a cover image for an event using Gemini Imagen.
    Requires events:write scope (admin only).
    Free-tier model: imagen-3.0-fast-generate-001
    Verify at: https://ai.google.dev/gemini-api/docs/image-generation
    """

    @transaction.atomic
    def post(self, r, pk):
        import base64

        access(r, "events:write", staff=True)
        ai_limit(r.user)
        event = get_object_or_404(Event, pk=pk)
        image_bytes, error = ai.generate_event_image(event)
        if image_bytes:
            event.image_data = base64.b64encode(image_bytes).decode()
            event.image_url = f"/events/{pk}/image.png"
            event.image_alt = (
                f"AI-generated cover illustration for {event.title} — {event.category}"
            )
            event.save(update_fields=["image_data", "image_url", "image_alt"])
            return ok(
                {
                    "image_url": event.image_url,
                    "image_alt": event.image_alt,
                    "source": "gemini",
                },
                201,
            )
        # Fallback: return friendly error; template SVG fallback is used in the UI
        return ok(
            {
                "image_url": "",
                "image_alt": "",
                "source": "fallback",
                "message": (
                    f"Image generation is currently unavailable ({error}). "
                    "The event will show a category-themed illustration automatically. "
                    "You can try again later or upload your own image URL."
                ),
            }
        )
