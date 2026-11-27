"""Durable outbox. A delivery ID stays stable across at-least-once retries."""

import hashlib
import hmac
import http.client
import ipaddress
import json
import os
import socket
import ssl
import time
import uuid
from datetime import timedelta
from urllib.parse import urlsplit

from django.db import transaction
from django.utils import timezone

from .models import Attempt, Delivery, Subscription

TOPICS = (
    "email.sent",
    "email.failed",
    "reminder.due",
    "event.created",
    "event.updated",
    "event.cancelled",
    "registration.created",
    "registration.cancelled",
)


LOCAL_DEMO_URL = "http://127.0.0.1:8090/events"


def local_demo(url):
    return (
        url == LOCAL_DEMO_URL
        and os.getenv("LOCAL_WEBHOOK_DEMO") == "1"
        and not os.getenv("VERCEL")
    )


def destination(url):
    parsed = urlsplit(url)
    if local_demo(url):
        return parsed
    allowed = {v.strip().lower() for v in os.getenv("WEBHOOK_HOSTS", "").split(",")}
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.hostname not in allowed
        or parsed.username
        or parsed.password
        or parsed.fragment
        or parsed.port not in (None, 443)
    ):
        raise ValueError("Use an approved HTTPS callback host on port 443.")
    return parsed


def secret(subscription_id):
    master = os.environ.get("WEBHOOK_SECRET", "campus-dev-webhook-secret").encode()
    return hmac.new(master, str(subscription_id).encode(), hashlib.sha256).hexdigest()


def signature(key, body):
    return "sha256=" + hmac.new(key.encode(), body, hashlib.sha256).hexdigest()


def enqueue(sub, topic, data):
    now = timezone.now()
    payload = dict(
        id=str(uuid.uuid4()), event=topic, created_at=now.isoformat(), data=data
    )
    return Delivery.objects.create(subscription=sub, payload=payload, due=now)


def publish(topic, event, extra=None, *, immediate=True):
    data = dict(
        event_id=event.pk,
        title=event.title,
        starts_at=event.starts_at.isoformat(),
        venue=event.venue,
    )
    data.update(extra or {})
    for sub in Subscription.objects.filter(active=True):
        if topic in sub.events:
            enqueue(sub, topic, data)
    if not immediate:
        return
    first = (
        Delivery.objects.filter(
            state="pending", due__lte=timezone.now(), subscription__active=True
        )
        .order_by("due")
        .first()
    )
    if first:
        transaction.on_commit(lambda: deliver(first.pk), robust=True)


def public_connection(target):
    addresses = socket.getaddrinfo(target.hostname, 443, type=socket.SOCK_STREAM)
    if not addresses or any(
        not ipaddress.ip_address(a[4][0]).is_global for a in addresses
    ):
        raise ValueError("Callback must resolve to a public address.")

    conn = http.client.HTTPSConnection(target.hostname, timeout=3)
    # Connect to the validated address and verify the original hostname via TLS.
    raw = socket.create_connection((addresses[0][4][0], 443), timeout=3)
    try:
        conn.sock = ssl.create_default_context().wrap_socket(
            raw, server_hostname=target.hostname
        )
    except Exception:
        raw.close()
        raise
    return conn


def transmit(sub, payload):
    target = destination(sub.url)
    body = json.dumps(payload, separators=(",", ":")).encode()
    conn = (
        http.client.HTTPConnection("127.0.0.1", 8090, timeout=3)
        if local_demo(sub.url)
        else public_connection(target)
    )
    try:
        path = target.path or "/"
        if target.query:
            path += "?" + target.query
        conn.request(
            "POST",
            path,
            body,
            {
                "Content-Type": "application/json",
                "X-Webhook-Signature": signature(secret(sub.pk), body),
            },
        )
        reply = conn.getresponse()
        return reply.status, reply.read(512).decode(errors="replace")
    finally:
        conn.close()


def deliver(pk):
    now = timezone.now()
    with transaction.atomic():
        row = (
            Delivery.objects.select_for_update()
            .select_related("subscription")
            .get(pk=pk)
        )
        if row.state != "pending" or row.due > now or not row.subscription.active:
            return
        row.attempts += 1
        row.due = now + timedelta(minutes=5)
        row.save(update_fields=["attempts", "due"])
        attempt = Attempt.objects.create(delivery=row, response="Attempt started")
    start = time.monotonic()
    try:
        status, reply = transmit(row.subscription, row.payload)
    except (OSError, ValueError, KeyError, http.client.HTTPException) as exc:
        status, reply = None, type(exc).__name__
    with transaction.atomic():
        Attempt.objects.filter(pk=attempt.pk).update(
            status=status,
            response=reply[:512],
            elapsed_ms=int(1000 * (time.monotonic() - start)),
        )
        state = (
            "sent"
            if status and 200 <= status < 300
            else "failed"
            if row.attempts >= 5
            else "pending"
        )
        Delivery.objects.filter(pk=pk, attempts=row.attempts).update(
            state=state,
            due=timezone.now() + timedelta(minutes=2 ** min(row.attempts, 8)),
        )
