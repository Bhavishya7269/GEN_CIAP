"""Verification and recovery mail use the same configured transport as event mail."""

import logging
import os
from datetime import timedelta
from email.message import EmailMessage
from email.policy import SMTP

from django.contrib.auth.models import User
from django.core import signing
from django.core.mail import send_mail
from django.db import transaction
from django.urls import reverse
from django.template.loader import render_to_string
from django.utils import timezone

from . import email_delivery
from .email_content import public_base_url
from .models import Profile

logger = logging.getLogger(__name__)
VERIFICATION_SALT = "campus.signup.email"
CHECK_INBOX = (
    "Open the verification link in your email and sign in to finish registration. "
    "Check your spam folder. To request another link, sign in again after one minute."
)


def send_link(address, subject, instruction, path):
    try:
        body = f"{instruction}\n\n{public_base_url()}{path}"
        html = render_to_string(
            "email/account.html",
            {
                "subject": subject,
                "instruction": instruction,
                "link": public_base_url() + path,
            },
        )
        sender = os.getenv("EMAIL_FROM_ADDRESS") or os.getenv("SMTP_USER")
        if (
            os.getenv("EMAIL_HOST")
            and not email_delivery.email_config_status()["configured"]
        ):
            send_mail(
                subject,
                body,
                os.getenv("DEFAULT_FROM_EMAIL") or sender,
                [address],
                html_message=html,
            )
        else:
            message = EmailMessage(policy=SMTP)
            if not sender:
                raise email_delivery.EmailConfigError("Email sender is missing")
            message["From"] = sender
            message["To"] = address
            message["Subject"] = subject
            message.set_content(body)
            message.add_alternative(html, subtype="html")
            email_delivery.submit(message, lambda: None)
    except Exception as exc:
        logger.warning("Account email delivery failed (%s)", type(exc).__name__)
        return False
    return True


def send_verification(user, next_url):
    token = signing.dumps([user.pk, user.email], salt=VERIFICATION_SALT)
    path = reverse(
        "verify_email", args=[token], query={"next": next_url} if next_url else None
    )
    return send_link(
        user.email,
        "Verify your Campus Events email",
        "Open this link within 24 hours and enter your password to verify your account.",
        path,
    )


def verification_identity(token):
    try:
        return signing.loads(token, salt=VERIFICATION_SALT, max_age=timedelta(days=1))
    except signing.BadSignature:
        return None


def pending_login(user, password, identity, next_url):
    """A valid inbox link and the signup password are both required to activate."""
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=user.pk)
        profile = Profile.objects.filter(
            user=user, verification_requested_at__isnull=False
        ).first()
        if user.is_active or not profile or not user.check_password(password):
            return None
        if identity == [user.pk, user.email]:
            user.is_active = True
            user.save(update_fields=["is_active"])
            profile.verification_requested_at = None
            profile.save(update_fields=["verification_requested_at"])
            return None
        now = timezone.now()
        if profile.verification_requested_at > now - timedelta(minutes=1):
            return CHECK_INBOX
        profile.verification_requested_at = now
        profile.save(update_fields=["verification_requested_at"])
    if send_verification(user, next_url):
        return CHECK_INBOX
    return "We could not send your verification email. Please try signing in again in one minute."
