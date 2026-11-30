import hashlib
import re
from datetime import timedelta
from unittest.mock import patch
from urllib.parse import unquote, urlsplit

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import Client, TestCase
from django.utils import timezone

from .models import Event, Notice, PasswordResetToken, Profile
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

    def capture_account_mail(self):
        transport = patch("campus.account_email.email_delivery.submit")
        self.addCleanup(transport.stop)
        return transport.start()

    def mailed_path(self, transport):
        message = transport.call_args.args[0]
        url = urlsplit(message.get_body(preferencelist=("plain",)).get_content().strip().splitlines()[-1])
        return url.path + (f"?{url.query}" if url.query else "")

    def test_signup_session_login_logout(self):
        mail = self.capture_account_mail()
        data = dict(
            name="Demo Student",
            username="demo_student2",
            email="Student2@example.test",
            age=12,
            password="testing local account",
            confirm_password="testing local account",
            department="Arts",
            year=2,
            is_staff=True,
        )
        self.assertRedirects(self.client.post("/signup/", data), "/login/")
        user = User.objects.get(email="student2@example.test")
        self.assertFalse(user.is_active)
        self.assertEqual(user.profile.age, 12)
        self.assertTrue(user.check_password(data["password"]))
        self.assertNotEqual(user.password, data["password"])
        self.assertContains(
            self.client.post("/login/", data), "Open the verification link"
        )
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(mail.call_count, 1)
        self.assertEqual(str(mail.call_args.args[0]["To"]), user.email)
        link = self.mailed_path(mail)
        self.assertContains(self.client.get(link), "Verify email and log in")
        user.refresh_from_db()
        self.assertFalse(user.is_active)
        self.assertRedirects(self.client.post(link, data), "/me/")
        self.assertContains(self.client.get("/me/"), "My registrations")
        self.assertEqual(self.client.get("/organizer/new/").status_code, 403)
        self.client.post("/logout/")
        self.assertEqual(self.client.get("/me/").status_code, 302)
        self.assertRedirects(self.client.post("/login/", data), "/me/")
        # Also verify logging in with the distinct username works
        self.client.post("/logout/")
        self.assertRedirects(
            self.client.post(
                "/login/",
                dict(email="demo_student2", password="testing local account"),
            ),
            "/me/",
        )

    def test_signup_fields_and_age_boundaries(self):
        page = self.client.get("/signup/")
        self.assertNotContains(page, "confirm_email")
        self.assertContains(page, 'type="email"', count=1)
        fields = page.context["form"]
        self.assertEqual(fields["username"].field.widget.attrs["autocomplete"], "username")
        self.assertEqual(fields["email"].field.widget.attrs["autocomplete"], "email")
        self.assertEqual(fields["department"].field.widget.attrs["autocomplete"], "off")
        self.assertTrue(
            all(
                fields[name].field.widget.attrs["autocomplete"] == "new-password"
                for name in ("password", "confirm_password")
            )
        )
        self.assertEqual(
            fields["age"].field.widget.attrs, {"step": 1, "min": 12, "max": 120}
        )
        login = self.client.get("/login/").context["form"]
        self.assertEqual(
            login["password"].field.widget.attrs["autocomplete"], "current-password"
        )
        self.assertEqual(login["email"].field.widget.attrs["autocomplete"], "username")
        ids = [field.id_for_label for form in (fields, login) for field in form]
        self.assertEqual(len(ids), len(set(ids)))
        data = dict(
            name="Testing Student",
            username="age_student",
            email="age@example.test",
            department="Arts",
            year=1,
            password="testing local account",
            confirm_password="testing local account",
        )
        mail = self.capture_account_mail()
        for value in ("", "-1", "0", "11", "12.5", "121", "999999", "abc"):
            with self.subTest(age=value):
                response = self.client.post("/signup/", dict(data, age=value))
                self.assertContains(
                    response, "Enter your age as a whole number from 12 to 120."
                )
                self.assertFalse(User.objects.filter(email=data["email"]).exists())
        mail.assert_not_called()
        self.assertRedirects(
            self.client.post("/signup/", dict(data, age=120)), "/login/"
        )

    def test_pending_account_delivery_failure_retry_and_expiry(self):
        mail = self.capture_account_mail()
        mail.side_effect = OSError("delivery failed")
        data = dict(
            name="Retry Student",
            username="retry_student",
            department="Arts",
            year=2,
            age=18,
            email="retry@example.test",
            password="testing local account",
            confirm_password="testing local account",
        )
        response = self.client.post("/signup/", data, follow=True)
        self.assertContains(response, "could not send the verification email")
        self.assertNotContains(response, "/verify-email/")
        user = User.objects.get(email=data["email"])
        self.assertFalse(user.is_active)
        mail.side_effect = None
        Profile.objects.filter(user=user).update(
            verification_requested_at=timezone.now() - timedelta(minutes=2)
        )
        self.assertContains(
            self.client.post("/login/", dict(data, password="wrong")),
            "Invalid email/username",
        )
        self.assertEqual(mail.call_count, 1)
        self.assertContains(
            self.client.post("/login/", data), "Open the verification link"
        )
        self.assertEqual(mail.call_count, 2)
        link = self.mailed_path(mail)
        with patch(
            "django.core.signing.time.time",
            return_value=timezone.now().timestamp() + 86401,
        ):
            self.assertRedirects(self.client.post(link, data), "/login/")
        self.assertContains(
            self.client.post(link, dict(data, password="wrong")),
            "Invalid email/username",
        )
        user.refresh_from_db()
        self.assertFalse(user.is_active)
        self.assertRedirects(self.client.post(link, data), "/me/")
        self.assertRedirects(self.client.get(link), "/login/")

    def test_disabled_legacy_account_stays_disabled(self):
        self.student.set_password("legacy-password")
        self.student.is_active = False
        self.student.save()
        mail = self.capture_account_mail()
        credentials = {"email": self.student.username, "password": "legacy-password"}
        self.assertContains(
            self.client.post("/login/", credentials), "Invalid email/username"
        )
        self.client.post("/forgot-password/", credentials)
        mail.assert_not_called()
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_recovery_delivery_failure_keeps_link_private(self):
        mail = self.capture_account_mail()
        mail.side_effect = OSError("delivery failed")
        known = self.client.post("/forgot-password/", {"email": self.student.username})
        unknown = self.client.post(
            "/forgot-password/", {"email": "missing@example.test"}
        )
        self.assertEqual(known.content, unknown.content)
        self.assertNotContains(known, "/reset-password/")
        mail.assert_called_once()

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

    def test_signup_confirm_password_validation(self):
        mismatch = dict(
            name="Mismatch User",
            username="mismatch_user",
            email="mismatch@example.test",
            age=18,
            department="Science",
            year=1,
            password="valid-password-123",
            confirm_password="different-password-123",
        )
        res = self.client.post("/signup/", mismatch)
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Passwords do not match.")
        self.assertFalse(User.objects.filter(username="mismatch_user").exists())

        duplicate = dict(
            name="Dup",
            username="dup_user",
            email="student@example.test",
            age=18,
            department="Science",
            year=1,
            password="valid-password-123",
            confirm_password="valid-password-123",
        )
        res_dup = self.client.post("/signup/", duplicate)
        self.assertContains(res_dup, "An account with this email already exists.")

    def test_event_login_and_signup_preserves_next_redirect(self):
        mail = self.capture_account_mail()
        event_url = f"/events/{self.event.pk}/"
        detail_res = self.client.get(event_url)
        self.assertContains(detail_res, f"/login/?next={event_url}")

        login_page = self.client.get(f"/login/?next={event_url}")
        self.assertContains(login_page, "Forgot Password?")
        self.assertContains(login_page, "Don't have an account?")
        self.assertContains(login_page, "Register")
        self.assertContains(login_page, f"/signup/?next=/events/{self.event.pk}/")

        # Signup via preserved next redirects to login preserving next
        signup_res = self.client.post(
            "/signup/",
            dict(
                name="Redirect Student",
                username="redir_student",
                email="redir@example.test",
                age=18,
                department="CS",
                year=3,
                password="strong-password-123",
                confirm_password="strong-password-123",
                next=event_url,
            ),
        )
        self.assertEqual(unquote(signup_res.url), f"/login/?next={event_url}")

        # Login via preserved next redirects straight back to event page
        login_res = self.client.post(
            self.mailed_path(mail),
            dict(
                email="redir@example.test",
                password="strong-password-123",
                next=event_url,
            ),
        )
        self.assertRedirects(login_res, event_url)

        # Open redirect protection rejects external host and sends student to dashboard
        self.client.post("/logout/")
        evil_res = self.client.post(
            "/login/",
            dict(
                email="redir@example.test",
                password="strong-password-123",
                next="https://evil.example/phish",
            ),
        )
        self.assertRedirects(evil_res, "/me/")

    def test_forgot_and_reset_password_flow(self):
        mail = self.capture_account_mail()

        # Unknown email does not crash or leak link
        unknown_res = self.client.post(
            "/forgot-password/", {"email": "nobody@example.test"}
        )
        self.assertEqual(unknown_res.status_code, 200)
        self.assertNotContains(unknown_res, "/reset-password/")

        # Registered email generates single-use link
        ok_res = self.client.post(
            "/forgot-password/", {"email": "student@example.test"}
        )
        self.assertEqual(ok_res.status_code, 200)
        self.assertNotContains(ok_res, "/reset-password/")
        match = re.fullmatch(
            r"/reset-password/([A-Za-z0-9_-]+)/", self.mailed_path(mail)
        )
        self.assertIsNotNone(match)
        reset_path = match.group(0)

        # Mismatching passwords rejected
        bad_reset = self.client.post(
            reset_path,
            {
                "password": "new-secure-password-1",
                "confirm_password": "other-password-2",
            },
        )
        self.assertEqual(bad_reset.status_code, 200)
        self.assertContains(bad_reset, "Passwords do not match.")

        # Matching passwords update password and redirect to login
        good_reset = self.client.post(
            reset_path,
            {
                "password": "new-secure-password-1",
                "confirm_password": "new-secure-password-1",
            },
        )
        self.assertRedirects(good_reset, "/login/")

        # Old password fails, new password succeeds
        bad_login = self.client.post(
            "/login/", {"email": "student@example.test", "password": "testing-password"}
        )
        self.assertEqual(bad_login.status_code, 200)
        self.assertContains(bad_login, "Invalid email/username or password")

        good_login = self.client.post(
            "/login/",
            {"email": "student@example.test", "password": "new-secure-password-1"},
        )
        self.assertRedirects(good_login, "/me/")

        # Single-use: reusing the same token is rejected
        reuse_res = self.client.get(reset_path)
        self.assertContains(reuse_res, "already been used")

        # Expired token is rejected
        raw2 = "expired-test-token-123"
        PasswordResetToken.objects.create(
            user=self.student,
            digest=hashlib.sha256(raw2.encode()).hexdigest(),
            expires=timezone.now() - timedelta(minutes=1),
        )
        expired_res = self.client.get(f"/reset-password/{raw2}/")
        self.assertContains(expired_res, "expired")

    def test_category_event_images_fallbacks_api_and_mismatch_ui(self):
        from campus.event_themes import (
            OFFICIAL_CATEGORIES,
            build_image_prompt,
            generate_category_svg_bytes,
        )

        # Every official category has valid SVG fallback & safe scene prompt
        for cat in OFFICIAL_CATEGORIES:
            svg = generate_category_svg_bytes(cat, f"{cat} Demo")
            self.assertTrue(svg.startswith(b"<svg"))
            prompt = build_image_prompt(f"{cat} Demo", cat, "Student campus event")
            self.assertIn("No text", prompt)
            self.assertIn("no real people's faces", prompt)

        # Live fallback preview endpoint
        prev = self.client.get("/events/fallback-preview.svg?category=Hackathon&title=HackSprint")
        self.assertEqual(prev.status_code, 200)
        self.assertEqual(prev["Content-Type"], "image/svg+xml")

        # Seeded events cover >= 6 distinct categories and all have images
        cats = set(Event.objects.values_list("category", flat=True))
        self.assertGreaterEqual(len(cats), 6)
        for ev in Event.objects.all():
            self.assertTrue(ev.image_url)

        # Admin edit form has live preview & mismatch warning
        self.client.force_login(self.staff)
        edit_page = self.client.get(f"/organizer/{self.event.pk}/edit/")
        self.assertContains(edit_page, "Image no longer matches the category")

        # Generate image API with optional category override
        gen = self.client.post(
            f"/api/v1/events/{self.event.pk}/generate-image/",
            data='{"category": "Hackathon"}',
            content_type="application/json",
        )
        self.assertEqual(gen.status_code, 200)
        body = gen.json()["data"]
        self.assertIn(body["image_source"], ("ai", "fallback"))
        detail = self.client.get(f"/api/v1/events/{self.event.pk}/").json()["data"]
        self.assertIn("image_url", detail)
        self.assertIn("image_alt", detail)
        self.assertIn("image_source", detail)

        # Student registration -> booked pass page renders 200
        self.client.force_login(self.student)
        reg_res = self.client.post(f"/events/{self.event.pk}/register/", follow=True)
        self.assertEqual(reg_res.status_code, 200)
        self.assertContains(reg_res, "You're registered!")

    def test_login_remember_me_username_staff_redirect_and_rate_limit(self):
        staff_u = User.objects.create_user(
            "staff_handle",
            email="staff2@example.test",
            password="testing-password-123",
            is_staff=True,
        )
        stud_u = User.objects.create_user(
            "stud_handle",
            email="stud2@example.test",
            password="testing-password-123",
        )
        # Login with username + remember_me=True -> 30-day session, staff -> /organizer/
        res_staff = self.client.post(
            "/login/",
            {
                "email": staff_u.username,
                "password": "testing-password-123",
                "remember_me": "on",
            },
        )
        self.assertRedirects(res_staff, "/organizer/")
        self.assertEqual(self.client.session.get_expiry_age(), 60 * 60 * 24 * 30)
        self.client.post("/logout/")

        # Login with remember_me unchecked -> browser-close session, student -> /me/
        res_student = self.client.post(
            "/login/",
            {"email": stud_u.username, "password": "testing-password-123"},
        )
        self.assertRedirects(res_student, "/me/")
        self.assertTrue(self.client.session.get_expire_at_browser_close())
        self.client.post("/logout/")

        # Rate limit after 5 failed attempts
        for _ in range(5):
            r = self.client.post(
                "/login/", {"email": "stud2@example.test", "password": "wrong-password"}
            )
            self.assertEqual(r.status_code, 200)
        blocked = self.client.post(
            "/login/",
            {"email": "stud2@example.test", "password": "testing-password-123"},
        )
        self.assertEqual(blocked.status_code, 429)
        self.assertContains(blocked, "Too many failed login attempts", status_code=429)
