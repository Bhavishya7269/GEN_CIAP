from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import connection, connections
from django.test import TransactionTestCase
from django.utils import timezone

from .models import Event
from .services import Conflict, change_seat


@skipUnless(connection.vendor == "postgresql", "Exercises PostgreSQL row locking")
class LastSeatTests(TransactionTestCase):
    def test_two_concurrent_students_one_seat(self):
        tomorrow = timezone.now() + timedelta(days=1)
        event = Event.objects.create(
            title="Studio visit",
            description="Tour",
            venue="Studio",
            category="Arts",
            starts_at=tomorrow,
            deadline=tomorrow,
            capacity=1,
        )
        users = [
            User.objects.create_user("student1"),
            User.objects.create_user("student2"),
        ]
        barrier = Barrier(2)

        def reserve(user):
            try:
                barrier.wait(timeout=5)
                change_seat(event.pk, user)
                return True
            except Conflict:
                return False
            finally:
                connections.close_all()

        with (
            patch("campus.ai.gemini", return_value={}),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            outcomes = list(pool.map(reserve, users))
        self.assertCountEqual(outcomes, [True, False])
        self.assertEqual(event.registrations.count(), 1)
