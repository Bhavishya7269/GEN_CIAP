from datetime import timedelta

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import Client, TestCase
from django.utils import timezone

from .models import Event, Notice
from .services import Conflict, change_seat


class CampusTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_events", verbosity=0)
        cls.event = Event.objects.first()
        cls.student = User.objects.create_user("student@example.test")
        cls.other = User.objects.create_user("other@example.test")
        cls.staff = User.objects.create_user("staff@example.test", is_staff=True)

    def test_seed_and_browse(self):
        call_command("seed_events")
        self.assertEqual(Event.objects.count(), 8)
        self.assertContains(self.client.get("/"), "Campus Code Jam")
        rows = self.client.get("/api/v1/events/?q=computing").json()["data"]
        self.assertEqual([r["title"] for r in rows], ["Campus Code Jam"])
        self.assertEqual(self.client.get("/api/v1/events/?page=-1").status_code, 422)

    def test_duplicate_full_and_released_seat(self):
        self.event.capacity = 1
        self.event.save()
        change_seat(self.event.pk, self.student)
        for user in (self.student, self.other):
            with self.assertRaises(Conflict):
                change_seat(self.event.pk, user)
        change_seat(self.event.pk, self.student, cancel=True)
        change_seat(self.event.pk, self.other)
        self.assertEqual(self.event.registrations.count(), 1)

    def test_closed_past_cancelled(self):
        now = timezone.now()
        for start, deadline, cancelled in [
            (1, -1, False),
            (-1, -2, False),
            (2, 1, True),
        ]:
            Event.objects.filter(pk=self.event.pk).update(
                starts_at=now + timedelta(days=start),
                deadline=now + timedelta(days=deadline),
                cancelled=cancelled,
            )
            with self.assertRaises(Conflict):
                change_seat(self.event.pk, self.student)

    def test_signup_session_login_logout(self):
        data = dict(
            name="Demo Student",
            email="Student2@example.test",
            password="testing local account",
            department="Arts",
            year=2,
            is_staff=True,
        )
        self.assertRedirects(self.client.post("/signup/", data), "/")
        self.assertContains(self.client.get("/me/"), "My registrations")
        self.assertEqual(self.client.get("/organizer/new/").status_code, 403)
        self.client.post("/logout/")
        self.assertEqual(self.client.get("/me/").status_code, 302)
        self.assertRedirects(self.client.post("/login/", data), "/")

    def test_organizer_workflow(self):
        self.client.force_login(self.staff)
        data = dict(
            title="Campus Reading",
            description="Read together.",
            venue="Library",
            category="Books",
            capacity=3,
            starts_at=self.event.starts_at.isoformat(),
            deadline=self.event.deadline.isoformat(),
        )
        self.client.post("/organizer/new/", data)
        event = Event.objects.get(title=data["title"])
        change_seat(event.pk, self.student)
        path = f"/organizer/{event.pk}/"
        self.assertContains(self.client.get(path + "registrants/"), "Registrants")
        self.client.post(path + "registrants/", {"message": "Meet upstairs."})
        self.client.post(path + "edit/", dict(data, venue="Hall"))
        self.client.post(path + "cancel/")
        event.refresh_from_db()
        self.assertEqual(event.venue, "Hall")
        self.assertTrue(event.cancelled)
        self.assertEqual(Notice.objects.filter(student=self.student).count(), 4)
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get("/me/"), "Meet upstairs.")
        self.assertEqual(self.client.get(path + "registrants/").status_code, 403)
        self.client.force_login(self.student)
        self.assertContains(self.client.get("/me/"), "Meet upstairs.")

    def test_registration_api_and_csrf(self):
        path = f"/api/v1/events/{self.event.pk}/registration/"
        self.assertEqual(self.client.post(path).status_code, 401)
        self.client.force_login(self.student)
        self.assertEqual(self.client.post(path).status_code, 201)
        self.assertEqual(self.client.post(path).status_code, 409)
        self.assertEqual(self.client.delete(path).status_code, 204)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.student)
        self.assertEqual(strict.post(path).status_code, 403)
