import os
import smtplib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from datetime import timezone as utc
from threading import Event as Signal
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import connection, connections
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from . import email_delivery as mail
from .email_content import message_for
from .models import (
    ApiKey,
    Delivery,
    EmailLog,
    Event,
    Notice,
    Registration,
    Subscription,
)
from .rest import digest
from .services import change_seat


def accepted(message, handoff):
    handoff()
    return "smtp-accepted-1"


def event_at(start):
    return Event.objects.create(
        title="Studio & Sound",
        description="Campus studio session.",
        venue="Room 4",
        category="Arts",
        starts_at=start,
        deadline=start,
        capacity=3,
        location_url="https://example.test/studio",
    )


class EventEmails(TestCase):
    def setUp(self):
        self.now = datetime(2027, 3, 28, 10, 30, tzinfo=utc.utc)
        self.clock = patch("django.utils.timezone.now", return_value=self.now).start()
        self.addCleanup(patch.stopall)
        patch.dict(
            os.environ,
            {
                "EMAIL_FROM_ADDRESS": "mail@example.test",
                "APP_BASE_URL": "https://campus.example",
                "EVENT_TIMEZONE": "Asia/Kolkata",
                "CRON_SECRET": "test-secret",
                "EMAIL_DAILY_LIMIT": "450",
            },
        ).start()
        self.real_submit = mail.submit
        self.smtp = patch.object(mail, "submit", side_effect=accepted).start()
        self.student = User.objects.create_user(
            "student", email="private@example.test", first_name="Mira Kumar"
        )
        self.event = event_at(datetime.fromisoformat("2027-03-28T16:30:00+05:30"))
        self.seat = Registration.objects.create(student=self.student, event=self.event)

    def test_due_boundary_in_same_tick_and_only_once(self):
        self.clock.return_value = self.now - timedelta(microseconds=1)
        self.assertEqual(mail.run_batch(), 0)
        self.clock.return_value = self.now
        self.assertEqual(mail.run_batch(), 1)
        self.assertEqual(mail.run_batch(), 0)
        self.seat.refresh_from_db()
        self.assertEqual(self.seat.reminder_sent_at, self.now)
        self.assertEqual(self.seat.reminder_attempts, 1)
        self.assertEqual(Notice.objects.filter(student=self.student).count(), 1)
        self.assertEqual(EmailLog.objects.get().provider_message_id, "smtp-accepted-1")

    def test_late_registration_and_cutoff_during_preparation(self):
        self.clock.return_value = self.event.starts_at - timedelta(seconds=1)

        def late(message, gate):
            self.clock.return_value = self.event.starts_at
            gate()
            self.fail("SMTP handoff after event start")

        self.smtp.side_effect = late
        self.assertEqual(mail.run_batch(), 0)
        self.assertFalse(EmailLog.objects.filter(status="sent").exists())
        self.assertEqual(mail.run_batch(), 0)

    def test_withdrawn_cancelled_and_opt_out(self):
        self.client.force_login(self.student)
        self.client.post("/me/email-preferences/")
        self.assertEqual(mail.run_batch(), 0)
        self.client.post("/me/email-preferences/", {"reminders": "on"})
        mail.queue_due(self.now)
        self.event.cancelled = True
        self.event.save()
        self.assertEqual(mail.run_batch(), 0)
        self.event.cancelled = False
        self.event.save()
        change_seat(self.event.pk, self.student, cancel=True)
        self.assertEqual(mail.run_batch(), 0)
        self.smtp.assert_not_called()

    def test_lifecycle_web_api_and_retry(self):
        self.seat.delete()
        self.client.force_login(self.student)
        self.assertEqual(
            self.client.post(f"/events/{self.event.pk}/register/").status_code, 302
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/events/{self.event.pk}/registration/"
            ).status_code,
            409,
        )
        confirm = EmailLog.objects.get(type="confirmation")
        Subscription.objects.create(
            owner=self.student,
            url="https://callback.example/",
            events=["email.failed", "email.sent"],
        )
        self.smtp.side_effect = smtplib.SMTPResponseException(451, b"try later")
        self.assertTrue(mail.dispatch(confirm.pk))
        self.assertFalse(mail.dispatch(confirm.pk))
        self.clock.return_value += timedelta(minutes=5)
        self.smtp.side_effect = accepted
        self.assertEqual(mail.run_batch(), 2)
        self.assertEqual(
            set(Delivery.objects.values_list("payload__event", flat=True)),
            {"email.failed", "email.sent"},
        )
        confirm.refresh_from_db()
        self.assertEqual(
            (confirm.status, confirm.attempts, confirm.to_email),
            ("sent", 2, "***@example.test"),
        )
        self.assertContains(self.client.get("/me/"), "Reminder · Sent")
        self.student.is_staff = True
        self.student.save()
        new_start = self.event.starts_at + timedelta(hours=2)
        route = f"/api/v1/events/{self.event.pk}/"
        self.assertEqual(
            self.client.patch(
                route,
                {"starts_at": new_start.isoformat()},
                content_type="application/json",
            ).status_code,
            200,
        )
        self.assertEqual(mail.run_batch(), 1)
        seat = Registration.objects.get()
        self.assertIsNone(seat.reminder_sent_at)
        self.assertEqual(seat.reminder_attempts, 0)
        self.clock.return_value = new_start - timedelta(minutes=29)
        self.assertEqual(mail.run_batch(), 1)
        self.assertEqual(
            EmailLog.objects.filter(type="reminder", status="sent").count(), 2
        )
        self.assertEqual(
            self.client.post(f"/organizer/{self.event.pk}/cancel/").status_code, 302
        )
        self.assertEqual(mail.run_batch(), 1)
        self.assertTrue(
            EmailLog.objects.filter(type="event_cancelled", status="sent").exists()
        )

    def test_ai_privacy_fallback_and_calendar(self):
        with patch("campus.ai.gemini", side_effect=TimeoutError) as ai:
            msg = message_for(
                "confirmation",
                self.event,
                self.student.first_name,
                self.student.email,
                "1",
            )
        prompt = ai.call_args.args[1]
        self.assertIn("Mira", prompt)
        self.assertNotIn("Kumar", prompt)
        self.assertNotIn("private@", prompt)
        plain = msg.get_body(preferencelist=("plain",)).get_content()
        self.assertIn("Welcome to Studio & Sound.", plain)
        self.assertIn("16:30 IST (Asia/Kolkata)", plain)
        self.assertIn("/booked/", plain)
        html = msg.get_body(preferencelist=("html",)).get_content()
        self.assertIn("Studio &amp; Sound", html)
        self.assertIn(self.event.location_url, html)
        ics = next(msg.iter_attachments()).get_payload(decode=True)
        self.assertIn(b"DTSTART:20270328T110000Z\r\n", ics)

    def test_registration_commits_before_immediate_attempt(self):
        self.seat.delete()
        self.client.force_login(self.student)
        with patch.object(mail, "kick") as kick:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(
                    f"/api/v1/events/{self.event.pk}/registration/"
                )
                self.assertEqual(response.status_code, 201)
                kick.assert_not_called()
                self.smtp.assert_not_called()
            kick.assert_called_once_with(EmailLog.objects.get(type="confirmation").pk)

    def test_smtp_envelope_and_acknowledgement(self):
        msg = message_for("confirmation", self.event, "Mira", self.student.email, 9)
        with (
            patch.dict(
                os.environ,
                {
                    "EMAIL_PROVIDER": "gmail",
                    "SMTP_USER": "faculty",
                    "SMTP_PASS": "demo",
                    "SMTP_HOST": "smtp.example.test",
                    "SMTP_PORT": "587",
                },
            ),
            patch("smtplib.SMTP") as connect,
        ):
            smtp = connect.return_value
            smtp.mail.return_value = smtp.rcpt.return_value = (250, b"ok")
            smtp.docmd.return_value = (354, b"send")
            smtp.getreply.return_value = (250, b"2.0.0 OK receipt-123 - gsmtp")
            # setUp intercepts submit for all other tests.
            receipt = self.real_submit(msg, lambda: self.assertFalse(smtp.send.called))
            self.assertEqual(receipt, "receipt-123")
            smtp.rcpt.assert_called_once_with(self.student.email)
            smtp.starttls.assert_called_once()
            smtp.login.assert_called_once()
            self.assertTrue(smtp.send.call_args.args[0].endswith(b"\r\n.\r\n"))
            smtp.close.assert_called_once()

    def test_secret_rate_limit_and_hidden_route(self):
        path = "/api/v1/internal/send-reminders"
        self.assertEqual(self.client.get(path).status_code, 405)
        self.assertEqual(self.client.post(path).status_code, 401)
        self.assertEqual(
            self.client.post(path, HTTP_AUTHORIZATION="Bearer wrong").status_code, 401
        )
        with patch.dict(os.environ, {"CRON_SECRET": ""}):
            self.assertEqual(
                self.client.post(path, HTTP_AUTHORIZATION="Bearer ").status_code, 401
            )
        self.assertEqual(
            self.client.post(path, HTTP_AUTHORIZATION="Bearer test-secret").json()[
                "data"
            ]["processed"],
            1,
        )
        self.assertEqual(
            self.client.post(path, HTTP_AUTHORIZATION="Bearer test-secret").status_code,
            429,
        )
        spec = self.client.get("/api/v1/openapi.json")
        self.assertNotIn(b"send-reminders", b"".join(spec.streaming_content))

    def test_scoped_logs_admin_resend_and_demo_recipient(self):
        mail.queue_due(self.now)
        row = EmailLog.objects.get()
        self.smtp.side_effect = ConnectionError
        for _ in range(3):
            mail.dispatch(row.pk)
            self.clock.return_value += timedelta(minutes=5)
        self.assertFalse(mail.dispatch(row.pk))
        self.client.force_login(self.student)
        path = f"/api/v1/events/{self.event.pk}/email-logs"
        self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(self.client.get("/organizer/email-logs/").status_code, 403)
        self.student.is_staff = True
        self.student.save()
        key = ApiKey.objects.create(
            owner=self.student,
            name="demo",
            digest=digest("demo"),
            scopes=["events:read"],
        )
        self.assertEqual(self.client.get(path, HTTP_X_API_KEY="demo").status_code, 403)
        key.scopes = ["email_logs:read"]
        key.save()
        result = self.client.get(path, HTTP_X_API_KEY="demo")
        self.assertEqual(result.json()["data"][0]["recipient"], "***@example.test")
        self.assertNotContains(result, self.student.email)
        self.assertContains(
            self.client.get("/organizer/email-logs/?status=failed"), "Resend"
        )
        self.client.post(f"/organizer/email-logs/{row.pk}/resend/")
        self.smtp.side_effect = accepted
        self.assertTrue(mail.dispatch(row.pk))
        self.client.post(
            "/organizer/email-test/",
            {"event": self.event.pk, "to": "stranger@example.test"},
        )
        self.assertEqual(str(self.smtp.call_args.args[0]["To"]), self.student.email)

    def test_budget_and_ambiguous_acceptance(self):
        mail.queue_due(self.now)
        row = EmailLog.objects.get()
        with patch.dict(os.environ, {"EMAIL_DAILY_LIMIT": "0"}):
            self.assertFalse(mail.dispatch(row.pk))
        self.smtp.side_effect = mail.Uncertain
        self.assertTrue(mail.dispatch(row.pk))
        self.clock.return_value += timedelta(minutes=5)
        self.assertFalse(mail.dispatch(row.pk))
        row.refresh_from_db()
        self.assertEqual((row.error_message, row.attempts), (mail.UNKNOWN, 1))

    def test_withdrawal_during_message_preparation(self):
        def withdraw(message, gate):
            self.seat.delete()
            gate()
            self.fail("Submitted after withdrawal")

        self.smtp.side_effect = withdraw
        self.assertEqual(mail.run_batch(), 0)

    def test_cron_send_reminders_get_and_post_and_webhook(self):
        from .models import Delivery, Subscription

        staff = User.objects.create_user("staff", email="staff@example.test", is_staff=True)
        Subscription.objects.create(
            owner=staff,
            url="https://hooks.example.test/cb",
            events=["reminder.due"],
        )
        soon = event_at(timezone.now() + timedelta(minutes=25))
        Registration.objects.create(student=self.student, event=soon)
        # Unauthorized without Bearer CRON_SECRET
        self.assertEqual(
            self.client.get("/api/v1/cron/send-reminders").status_code, 401
        )
        self.assertEqual(
            self.client.post("/api/v1/cron/send-reminders").status_code, 401
        )
        mail.queue_confirmation(self.seat)
        with patch.dict(os.environ, {"CRON_SECRET": "test-cron-secret"}):
            res = self.client.get(
                "/api/v1/cron/send-reminders",
                HTTP_AUTHORIZATION="Bearer test-cron-secret",
            )
            self.assertEqual(res.status_code, 200)
            self.assertTrue(
                Delivery.objects.filter(
                    payload__event="reminder.due", payload__data__event_id=soon.pk
                ).exists()
            )
        self.seat.refresh_from_db()
        self.assertIsNotNone(self.seat.confirmation_sent_at)

    def test_admin_email_logs_resend_and_registration_status_fields(self):
        mail.queue_confirmation(self.seat)
        mail.run_batch()
        self.client.force_login(self.student)
        mine = self.client.get("/api/v1/me/registrations/").json()["data"]
        self.assertEqual(len(mine), 1)
        self.assertIn("confirmation_sent", mine[0])
        self.assertIn("reminder_sent", mine[0])

        staff = User.objects.create_user(
            "staff2", email="staff2@example.test", is_staff=True
        )
        self.client.force_login(staff)
        logs_res = self.client.get(
            f"/api/v1/email-logs/?event_id={self.event.pk}&type=confirmation"
        )
        self.assertEqual(logs_res.status_code, 200)
        self.assertEqual(len(logs_res.json()["data"]), 1)

        resend = self.client.post(
            f"/api/v1/registrations/{self.seat.pk}/resend-confirmation/"
        )
        self.assertEqual(resend.status_code, 200)
        self.assertEqual(resend.json()["data"]["status"], "sent")


class EmailProviderTests(TestCase):
    def test_missing_smtp_env_never_exposes_keyerror_and_keeps_booking(self):
        event = event_at(timezone.now() + timedelta(days=2))
        student = User.objects.create_user(
            "stu_cfg@example.test", email="stu_cfg@example.test"
        )
        seat = Registration.objects.create(student=student, event=event)
        with patch.dict(
            os.environ,
            {
                "EMAIL_PROVIDER": "gmail",
                "SMTP_HOST": "",
                "SMTP_USER": "",
                "SMTP_PASS": "",
                "EMAIL_FROM_ADDRESS": "",
                "RESEND_API_KEY": "",
                "EMAIL_API_KEY": "",
            },
        ):
            row = mail.new_log(seat, event, "confirmation")
            row.save()
            mail.dispatch(row.pk)
            row.refresh_from_db()
            self.assertEqual(row.status, "failed")
            self.assertNotIn("KeyError", row.error_message)
            self.assertTrue(
                row.error_message.startswith(("Missing env:", "Email service", "Temporary", "Unsupported")),
                row.error_message,
            )

        self.client.force_login(student)
        booked_page = self.client.get(f"/events/{event.pk}/booked/")
        self.assertEqual(booked_page.status_code, 200)
        self.assertNotContains(booked_page, "KeyError")
        self.assertContains(booked_page, "Retry Confirmation Email")

        # Retrying never creates a duplicate registration
        retry_res = self.client.post(f"/events/{event.pk}/retry-email/", follow=True)
        self.assertEqual(retry_res.status_code, 200)
        self.assertEqual(Registration.objects.filter(student=student, event=event).count(), 1)

    def test_resend_provider_submission(self):
        from email.message import EmailMessage

        msg = EmailMessage()
        msg["Subject"] = "Test Subject"
        msg["To"] = "student@example.test"
        msg.set_content("Plain body")
        msg.add_alternative("<p>HTML body</p>", subtype="html")

        class FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return b'{"id":"re_12345"}'

        with (
            patch.dict(
                os.environ,
                {
                    "EMAIL_PROVIDER": "resend",
                    "RESEND_API_KEY": "re_test_key",
                    "EMAIL_FROM_ADDRESS": "events@example.test",
                },
            ),
            patch("urllib.request.urlopen", return_value=FakeResp()) as mock_open,
        ):
            msg_id = mail.submit(msg, lambda: None)
            self.assertEqual(msg_id, "re_12345")
            mock_open.assert_called_once()


@skipUnless(
    connection.vendor == "postgresql", "Uses independent PostgreSQL connections"
)
class ConcurrentDispatch(TransactionTestCase):
    def test_two_workers_one_smtp_submission(self):
        event = event_at(timezone.now() + timedelta(minutes=25))
        student = User.objects.create_user("s", email="s@example.test")
        Registration.objects.create(student=student, event=event)
        mail.queue_due(timezone.now())
        pk = EmailLog.objects.get().pk
        waiting, release = Signal(), Signal()

        def send(msg, gate):
            waiting.set()
            self.assertTrue(release.wait(5))
            return accepted(msg, gate)

        def worker():
            try:
                return mail.dispatch(pk)
            finally:
                connections.close_all()

        with (
            patch.dict(os.environ, {"EMAIL_FROM_ADDRESS": "demo@example.test"}),
            patch.object(mail, "submit", side_effect=send) as smtp,
            ThreadPoolExecutor(2) as pool,
        ):
            first = pool.submit(worker)
            self.assertTrue(waiting.wait(5))
            try:
                self.assertFalse(pool.submit(worker).result(timeout=5))
            finally:
                release.set()
            self.assertTrue(first.result(timeout=5))
            smtp.assert_called_once()
