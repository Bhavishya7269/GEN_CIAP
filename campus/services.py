from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from .models import Event, Notice, Registration


class Conflict(Exception):
    pass


def locked_event(pk):
    return get_object_or_404(Event.objects.select_for_update(), pk=pk)


def broadcast(event, message):
    Notice.objects.bulk_create(
        [
            Notice(student_id=student, event=event, message=message)
            for student in event.registrations.values_list("student_id", flat=True)
        ]
    )


@transaction.atomic
def change_seat(pk, user, cancel=False):
    # All seat and capacity changes lock the same event before counting.
    event = locked_event(pk)
    seat = Registration.objects.filter(event=event, student=user)
    if cancel:
        if not seat.exists():
            raise Conflict("You do not have a registration for this event.")
        seat.delete()
        message = f"You cancelled your registration for {event.title}."
    else:
        if seat.exists():
            raise Conflict("You already have a seat at this event.")
        if event.cancelled or min(event.starts_at, event.deadline) <= timezone.now():
            raise Conflict("Registration has closed for this event.")
        if event.registrations.count() >= event.capacity:
            raise Conflict("All seats have been taken.")
        from django.core.exceptions import ValidationError
        from django.core.validators import validate_email

        from .email_delivery import queue_confirmation, recipient

        address = recipient(user)
        if address:
            try:
                validate_email(address)
            except ValidationError as exc:
                raise Conflict(
                    "Your account needs a valid email address to register."
                ) from exc
        booked = Registration.objects.create(student=user, event=event)
        queue_confirmation(booked)
        message = f"Your seat is confirmed for {event.title} at {event.venue}."
    from . import ai, hooks

    if not cancel:
        message = ai.notice("confirmation", event)
    hooks.publish(
        "registration.cancelled" if cancel else "registration.created",
        event,
        {"student_id": user.pk},
    )
    Notice.objects.create(student=user, event=event, message=message)
