"""Transactional email outbox. All network activity happens outside seat transactions."""

import logging
import os
import re
import smtplib
import ssl
import time
import uuid
from datetime import timedelta
from threading import BoundedSemaphore, Thread

from django.core.exceptions import ValidationError
from django.db import connections, transaction
from django.db.models import Case, Exists, F, OuterRef, Q, Value, When
from django.utils import timezone
from django.utils.crypto import salted_hmac

from . import hooks
from .email_content import message_for
from .models import EmailDispatchState, EmailLog, Notice, Registration

logger = logging.getLogger(__name__)
immediate_slots = BoundedSemaphore(2)
LEASE = timedelta(minutes=2)
BATCH = 8
SUBMITTING = "Awaiting SMTP acknowledgement"
UNKNOWN = "Acceptance unknown. Check sender history before resending."


def recipient(user):
    # Older demo accounts may use an email as their username with an empty email field.
    return user.email or (user.username if "@" in user.username else "")


def masked(address):
    return "***@" + address.rsplit("@", 1)[1] if "@" in address else "Unavailable"


def address_digest(address):
    return salted_hmac("event-email-address", address, algorithm="sha256").hexdigest()


def new_log(seat, event, kind):
    return EmailLog(
        registration=seat,
        user_id=seat.student_id,
        event=event,
        type=kind,
        version=event.schedule_version,
        to_email=masked(recipient(seat.student)),
        recipient_digest=address_digest(recipient(seat.student)),
        due_at=timezone.now(),
    )


def queue_confirmation(seat):
    row = new_log(seat, seat.event, "confirmation")
    row.save()
    transaction.on_commit(lambda: kick(row.pk), robust=True)


def kick(pk):
    # On Vercel serverless, background threads freeze once the response returns,
    # so run the first attempt synchronously inside try/except (non-blocking on failure).
    if os.getenv("VERCEL"):
        try:
            dispatch(pk)
        except Exception as exc:
            logger.error("Email worker %s: %s", pk, type(exc).__name__)
        return

    # Locally, a short best-effort background attempt keeps form submit snappy.
    if not immediate_slots.acquire(blocking=False):
        return

    def attempt():
        try:
            dispatch(pk)
        except Exception as exc:
            logger.error("Email worker %s: %s", pk, type(exc).__name__)
        finally:
            connections.close_all()
            immediate_slots.release()

    try:
        Thread(target=attempt, daemon=True, name="registration-email").start()
    except RuntimeError:
        immediate_slots.release()


def schedule_changed(event, previous_start):
    if not event.cancelled and event.starts_at == previous_start:
        return
    kind = "event_cancelled" if event.cancelled else "event_updated"
    event.schedule_version += 1
    event.save(update_fields=["schedule_version"])
    event.registrations.update(reminder_sent_at=None, reminder_attempts=0)
    seats = event.registrations.select_related("student").iterator(chunk_size=250)
    EmailLog.objects.bulk_create(
        (new_log(s, event, kind) for s in seats), batch_size=250
    )


def eligible(now):
    active = Q(registration__isnull=False)
    current = Q(version=F("event__schedule_version"))
    upcoming = Q(event__cancelled=False, event__starts_at__gt=now)
    reminders = Q(
        type="reminder",
        event__starts_at__lte=now + timedelta(minutes=30),
        registration__reminder_sent_at__isnull=True,
    ) & ~Q(user__emailpreference__reminder_emails=False)
    return EmailLog.objects.filter(
        active
        & (
            (Q(type="event_cancelled", event__cancelled=True) & current)
            | Q(type__in=["confirmation", "waitlist"], event__cancelled=False)
            | (upcoming & current & (Q(type="event_updated") | reminders))
        )
    )


@transaction.atomic
def queue_due(now):
    existing = EmailLog.objects.filter(
        registration_id=OuterRef("pk"),
        type="reminder",
        version=OuterRef("event__schedule_version"),
    )
    seats = (
        Registration.objects.filter(
            event__cancelled=False,
            event__starts_at__gt=now,
            event__starts_at__lte=now + timedelta(minutes=30),
            reminder_sent_at__isnull=True,
        )
        .exclude(student__emailpreference__reminder_emails=False)
        .filter(~Exists(existing))
        .select_for_update(of=("self",))
        .select_related("student", "event")
        .order_by("event__starts_at", "pk")[:BATCH]
    )
    for seat in seats:
        row = new_log(seat, seat.event, "reminder")
        _, created = EmailLog.objects.get_or_create(
            registration=seat,
            version=row.version,
            type=row.type,
            defaults=dict(
                user_id=row.user_id,
                event_id=row.event_id,
                to_email=row.to_email,
                recipient_digest=row.recipient_digest,
                due_at=now,
            ),
        )
        if created:
            Notice.objects.create(
                student_id=seat.student_id,
                event_id=seat.event_id,
                message=f"Starting soon: {seat.event.title} at {seat.event.venue}.",
            )


def locked_state():
    state, _ = EmailDispatchState.objects.select_for_update().get_or_create(pk=1)
    return state


@transaction.atomic
def reserve_budget():
    state = locked_state()
    now = timezone.now()
    if state.pause_until and state.pause_until > now:
        return False
    cutoff = (now - timedelta(days=1)).timestamp()
    recent = [t for t in state.reservations if t > cutoff]
    limit = int(os.getenv("EMAIL_DAILY_LIMIT", "450"))
    if os.getenv("EMAIL_PROVIDER", "gmail") == "gmail":
        limit = min(limit, 500)
    if len(recent) >= limit:
        return False
    state.reservations = recent + [now.timestamp()]
    state.save(update_fields=["reservations"])
    return True


class Obsolete(Exception):
    pass


class Uncertain(Exception):
    pass


class EmailConfigError(Exception):
    pass


def _submit_resend(message, before_data):
    import base64
    import json
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    api_key = (os.getenv("RESEND_API_KEY") or os.getenv("EMAIL_API_KEY") or "").strip()
    sender = (os.getenv("EMAIL_FROM_ADDRESS") or "").strip()
    from_name = (os.getenv("EMAIL_FROM_NAME") or "Campus Calendar").strip()
    if not api_key or not sender:
        logger.error("Resend configuration incomplete (RESEND_API_KEY/EMAIL_FROM_ADDRESS).")
        raise EmailConfigError("Email service is not configured")

    text_body = ""
    html_body = ""
    attachments = []
    for part in message.walk():
        if part.is_multipart():
            continue
        ctype = part.get_content_type()
        disp = part.get_content_disposition()
        if disp == "attachment":
            attachments.append(
                {
                    "filename": part.get_filename() or "event.ics",
                    "content": base64.b64encode(part.get_payload(decode=True) or b"").decode("ascii"),
                }
            )
        elif ctype == "text/plain" and not text_body:
            text_body = part.get_content()
        elif ctype == "text/html" and not html_body:
            html_body = part.get_content()

    payload = {
        "from": f"{from_name} <{sender}>",
        "to": [message["To"].addresses[0].addr_spec if hasattr(message["To"], "addresses") else str(message["To"])],
        "subject": str(message["Subject"]),
        "text": text_body or str(message["Subject"]),
    }
    if html_body:
        payload["html"] = html_body
    if attachments:
        payload["attachments"] = attachments

    before_data()
    req = Request(
        "https://api.resend.com/emails",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "CampusCalendar/1.0",
        },
    )
    try:
        with urlopen(req, timeout=8) as resp:
            data = json.load(resp)
            return str(data.get("id", ""))[:160]
    except HTTPError as exc:
        body = exc.read(200).decode(errors="replace")
        logger.error("Resend API error %s: %s", exc.code, body)
        raise OSError(f"Email provider rejected request ({exc.code})") from exc
    except URLError as exc:
        logger.error("Resend network error: %s", exc.reason)
        raise Uncertain from exc


def _resolve_provider():
    provider = os.getenv("EMAIL_PROVIDER", "gmail").strip().lower()
    if provider in ("gmail", "smtp", "resend", "brevo"):
        return provider
    # If EMAIL_PROVIDER has an unexpected value, auto-detect from configured credentials
    if os.getenv("SMTP_HOST") and os.getenv("SMTP_USER") and os.getenv("SMTP_PASS"):
        return "gmail" if "gmail" in os.getenv("SMTP_HOST", "").lower() else "smtp"
    if os.getenv("RESEND_API_KEY"):
        return "resend"
    if os.getenv("BREVO_API_KEY"):
        return "brevo"
    return provider


def email_config_status():
    """Return non-secret diagnostic status for configured mail provider."""
    provider = _resolve_provider()
    if provider == "resend" or (
        (os.getenv("RESEND_API_KEY") or os.getenv("EMAIL_API_KEY"))
        and not os.getenv("SMTP_HOST")
        and provider != "brevo"
    ):
        missing = []
        if not (os.getenv("RESEND_API_KEY") or os.getenv("EMAIL_API_KEY")):
            missing.append("RESEND_API_KEY")
        if not (os.getenv("EMAIL_FROM_ADDRESS") or "").strip():
            missing.append("EMAIL_FROM_ADDRESS")
        return {"provider": "resend", "configured": not missing, "missing": missing}
    if provider == "brevo":
        missing = []
        if not (os.getenv("BREVO_API_KEY") or os.getenv("EMAIL_API_KEY")):
            missing.append("BREVO_API_KEY")
        if not (os.getenv("EMAIL_FROM_ADDRESS") or "").strip():
            missing.append("EMAIL_FROM_ADDRESS")
        return {"provider": "brevo", "configured": not missing, "missing": missing}
    if provider not in ("gmail", "smtp"):
        return {
            "provider": "invalid",
            "configured": False,
            "missing": ["EMAIL_PROVIDER"],
        }
    host = (os.getenv("SMTP_HOST") or "smtp.gmail.com").strip()
    user = (os.getenv("SMTP_USER") or "").strip()
    password = (os.getenv("SMTP_PASS") or "").strip()
    sender = (os.getenv("EMAIL_FROM_ADDRESS") or user).strip()
    missing = [
        k
        for k, v in (
            ("SMTP_HOST", host),
            ("SMTP_USER", user),
            ("SMTP_PASS", password),
            ("EMAIL_FROM_ADDRESS", sender),
        )
        if not v
    ]
    return {"provider": provider, "configured": not missing, "missing": missing}


def _submit_brevo(message, before_data):
    import base64
    import json
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    api_key = (os.getenv("BREVO_API_KEY") or os.getenv("EMAIL_API_KEY") or "").strip()
    sender = (os.getenv("EMAIL_FROM_ADDRESS") or "").strip()
    from_name = (os.getenv("EMAIL_FROM_NAME") or "Campus Calendar").strip()
    if not api_key or not sender:
        raise EmailConfigError("Missing env: BREVO_API_KEY/EMAIL_FROM_ADDRESS")

    text_body = ""
    html_body = ""
    attachments = []
    for part in message.walk():
        if part.is_multipart():
            continue
        ctype = part.get_content_type()
        disp = part.get_content_disposition()
        if disp == "attachment":
            attachments.append(
                {
                    "name": part.get_filename() or "event.ics",
                    "content": base64.b64encode(part.get_payload(decode=True) or b"").decode("ascii"),
                }
            )
        elif ctype == "text/plain" and not text_body:
            text_body = part.get_content()
        elif ctype == "text/html" and not html_body:
            html_body = part.get_content()

    to_addr = (
        message["To"].addresses[0].addr_spec
        if hasattr(message["To"], "addresses")
        else str(message["To"])
    )
    payload = {
        "sender": {"name": from_name, "email": sender},
        "to": [{"email": to_addr}],
        "subject": str(message["Subject"]),
        "textContent": text_body or str(message["Subject"]),
    }
    if html_body:
        payload["htmlContent"] = html_body
    if attachments:
        payload["attachment"] = attachments

    before_data()
    req = Request(
        "https://api.brevo.com/v3/smtp/email",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urlopen(req, timeout=8) as resp:
            data = json.load(resp)
            return str(data.get("messageId", ""))[:160]
    except HTTPError as exc:
        body = exc.read(200).decode(errors="replace")
        logger.error("Brevo API error %s: %s", exc.code, body)
        raise OSError(f"Brevo API rejected ({exc.code})") from exc
    except URLError as exc:
        logger.error("Brevo network error: %s", exc.reason)
        raise Uncertain from exc


def submit(message, before_data):
    provider = _resolve_provider()
    if provider == "brevo":
        return _submit_brevo(message, before_data)
    if provider == "resend" or (
        (os.getenv("RESEND_API_KEY") or os.getenv("EMAIL_API_KEY"))
        and not os.getenv("SMTP_HOST")
    ):
        return _submit_resend(message, before_data)
    if provider not in ("gmail", "smtp"):
        logger.error("Unsupported EMAIL_PROVIDER configured")
        raise EmailConfigError("Unsupported EMAIL_PROVIDER")
    host = (os.getenv("SMTP_HOST") or "smtp.gmail.com").strip()
    user = (os.getenv("SMTP_USER") or "").strip()
    password = (os.getenv("SMTP_PASS") or "").strip()
    if provider == "gmail":
        password = password.replace(" ", "")
    sender = (os.getenv("EMAIL_FROM_ADDRESS") or user).strip()
    missing = [
        k
        for k, v in (
            ("SMTP_HOST", host),
            ("SMTP_USER", user),
            ("SMTP_PASS", password),
            ("EMAIL_FROM_ADDRESS", sender),
        )
        if not v
    ]
    if missing:
        logger.error("Missing email environment variable(s): %s", ", ".join(missing))
        raise EmailConfigError(f"Missing env: {', '.join(missing)}")
    port = int(os.getenv("SMTP_PORT", "587"))
    ctx = ssl.create_default_context()
    smtp = (
        smtplib.SMTP_SSL(host, port, timeout=10, context=ctx)
        if port == 465
        else smtplib.SMTP(host, port, timeout=10)
    )
    try:
        smtp.ehlo()
        if port != 465:
            smtp.starttls(context=ctx)
            smtp.ehlo()
        smtp.login(user, password)
        code, reply = smtp.mail(sender)
        if code != 250:
            raise smtplib.SMTPResponseException(code, reply)
        code, reply = smtp.rcpt(message["To"].addresses[0].addr_spec)
        if code not in (250, 251):
            raise smtplib.SMTPResponseException(code, reply)
        # SMTP requires dot-stuffing and a terminating line. Check eligibility
        # after the server is ready so a slow handshake cannot send a late reminder.
        data = (
            re.sub(rb"(?m)^\.", b"..", message.as_bytes()).rstrip(b"\r\n")
            + b"\r\n.\r\n"
        )
        code, reply = smtp.docmd("DATA")
        if code != 354:
            raise smtplib.SMTPResponseException(code, reply)
        before_data()
        try:
            smtp.send(data)
            code, reply = smtp.getreply()
        except OSError as exc:
            # A dropped connection after DATA may already have delivered the message.
            raise Uncertain from exc
        if code != 250:
            raise smtplib.SMTPResponseException(code, reply)
        # Gmail returns "2.0.0 OK <queue id> - gsmtp"; other relays vary.
        match = re.search(rb"\bOK\s+([a-zA-Z0-9._-]+)", reply, re.I)
        return match.group(1).decode()[:160] if match else ""
    finally:
        smtp.close()


def recover(now):
    stale = EmailLog.objects.filter(claimed_at__lt=now - LEASE, claim__isnull=False)
    stale.filter(error_message=SUBMITTING).update(
        status="failed", error_message=UNKNOWN, claim=None, claimed_at=None
    )
    stale.exclude(error_message=SUBMITTING).update(
        status="failed",
        error_message="Interrupted before submission",
        claim=None,
        claimed_at=None,
    )


def dispatch(pk):
    now = timezone.now()
    token = uuid.uuid4()
    ready = (
        eligible(now)
        .filter(pk=pk, claim__isnull=True, due_at__lte=now, attempts__lt=3)
        .exclude(status="sent")
        .exclude(error_message=UNKNOWN)
    )
    with transaction.atomic():
        candidate = (
            EmailLog.objects.filter(
                pk__in=ready.values("pk"),
                claim__isnull=True,
                due_at__lte=now,
                attempts__lt=3,
            )
            .exclude(status="sent")
            .exclude(error_message=UNKNOWN)
        )
        if not candidate.update(claim=token, claimed_at=now):
            return False
        owned = EmailLog.objects.filter(pk=pk, claim=token)
        if not reserve_budget():
            owned.update(claim=None, claimed_at=None)
            return False
        owned.update(attempts=F("attempts") + 1)
    row = owned.select_related("event", "user").first()
    if not row:
        return False
    if row.type == "reminder":
        Registration.objects.filter(
            pk=row.registration_id, event__schedule_version=row.version
        ).update(reminder_attempts=row.attempts)

    def handoff():
        current = eligible(timezone.now()).filter(
            pk=pk, claim=token, event__schedule_version=row.event.schedule_version
        )
        if not current.update(error_message=SUBMITTING):
            raise Obsolete

    error = ""
    provider_id = ""
    try:
        address = recipient(row.user)
        if row.recipient_digest != address_digest(address):
            raise ValidationError("Address changed")
        msg = message_for(row.type, row.event, row.user.first_name, address, row.registration_id or row.pk)
        provider_id = submit(msg, handoff)
    except Obsolete:
        owned.update(
            claim=None, claimed_at=None, error_message="", attempts=F("attempts") - 1
        )
        return False
    except Uncertain:
        error = UNKNOWN
    except EmailConfigError as exc:
        error = str(exc)[:150]
    except smtplib.SMTPResponseException as exc:
        logger.exception("Email %s SMTP error %s", pk, exc.smtp_code)
        error = f"SMTP {exc.smtp_code}"
        if (
            exc.smtp_code in (421, 450, 451, 452, 454)
            or b"limit" in (exc.smtp_error or b"").lower()
        ):
            pause = (
                timedelta(hours=24)
                if b"limit" in (exc.smtp_error or b"").lower()
                else timedelta(minutes=5)
            )
            EmailDispatchState.objects.filter(pk=1).update(
                pause_until=timezone.now() + pause
            )
    except Exception as exc:
        logger.exception("Email %s failed (%s)", pk, type(exc).__name__)
        if isinstance(exc, TimeoutError):
            error = "Connection timed out"
        elif isinstance(exc, OSError):
            error = f"Network error ({type(exc).__name__})"[:150]
        else:
            error = "Temporary delivery error"
    now = timezone.now()
    with transaction.atomic():
        status = "failed" if error else "sent"
        if not owned.update(
            status=status,
            error_message=error,
            provider_message_id=provider_id,
            claim=None,
            claimed_at=None,
            sent_at=None if error else now,
            due_at=now + timedelta(seconds=30),
        ):
            return False
        if row.type == "confirmation" and not error:
            Registration.objects.filter(pk=row.registration_id).update(
                confirmation_sent_at=now
            )
        if row.type == "reminder" and not error:
            Registration.objects.filter(
                pk=row.registration_id, event__schedule_version=row.version
            ).update(reminder_sent_at=now)
            hooks.publish(
                "reminder.due",
                row.event,
                {"registration_id": row.registration_id, "user_id": row.user_id},
                immediate=False,
            )
        hooks.publish(
            "email." + status,
            row.event,
            {"email_log_id": pk, "type": row.type, "attempt": row.attempts},
            immediate=False,
        )
    if error:
        logger.warning("Email %s attempt %s: %s", pk, row.attempts, error)
    return True


def run_batch():
    start = time.monotonic()
    now = timezone.now()
    recover(now)
    queue_due(now)
    now = timezone.now()
    query = (
        eligible(now)
        .filter(claim__isnull=True, attempts__lt=3, due_at__lte=now)
        .exclude(status="sent")
        .exclude(error_message=UNKNOWN)
        .order_by(
            Case(When(type="reminder", then=Value(0)), default=Value(1)),
            "event__starts_at",
            "id",
        )
    )
    processed = 0
    for pk in list(query.values_list("pk", flat=True)[:BATCH]):
        if time.monotonic() - start >= 12:
            break
        processed += int(dispatch(pk))
    return processed
