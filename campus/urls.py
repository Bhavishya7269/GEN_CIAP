from django.urls import include, path

from . import api, email_views
from . import views as v
from .jobs import scheduled

urlpatterns = [
    path("", v.home, name="home"),
    path("events/<int:pk>/", v.detail, name="detail"),
    path("events/fallback-preview.svg", api.fallback_preview, name="fallback_preview"),
    path("events/<int:pk>/image.png", api.image_serve, name="event_image"),
    path("signup/", v.account, {"mode": "signup"}, name="signup"),
    path("login/", v.account, {"mode": "login"}, name="login"),
    path("verify-email/<str:token>/", v.account, {"mode": "login"}, name="verify_email"),
    path("forgot-password/", v.forgot_password, name="forgot_password"),
    path("reset-password/<str:token>/", v.reset_password, name="reset_password"),
    path("logout/", v.logout, name="logout"),
    path("me/", v.dashboard, name="dashboard"),
    path("events/<int:pk>/register/", v.seat, name="register"),
    path("events/<int:pk>/booked/", v.booked, name="booked"),
    path("events/<int:pk>/retry-email/", v.retry_confirmation_email, name="retry_email"),
    path("events/<int:pk>/withdraw/", v.seat, {"cancel": True}, name="withdraw"),
    path("organizer/", v.organizer_dashboard, name="organizer_dashboard"),
    path("organizer/new/", v.edit, name="new"),
    path("organizer/<int:pk>/edit/", v.edit, name="edit"),
    path("organizer/<int:pk>/cancel/", v.cancel_event, name="cancel"),
    path("organizer/<int:pk>/registrants/", v.roster, name="roster"),
    path("me/email-preferences/", email_views.preferences, name="email_preferences"),
    path("organizer/email-logs/", email_views.logs, name="email_logs"),
    path(
        "organizer/email-logs/<int:pk>/resend/", email_views.resend, name="email_resend"
    ),
    path("organizer/email-test/", email_views.send_test, name="email_test"),
    path("api/v1/cron/send-reminders", email_views.cron_reminders),
    path("api/v1/internal/send-reminders", email_views.cron),
    path("api/v1/", include("campus.routes")),
]


urlpatterns += [
    path("assistant/", v.assistant),
    path("integrations/", v.integrations),
    path("internal/maintenance/", scheduled),
]
urlpatterns.append(path("api/v1/openapi.json", api.schema))
urlpatterns.append(path("api/v1/docs/", api.swagger_ui))


def not_found(request, exception):
    if request.path.startswith("/api/"):
        return api.failure(404, "Resource not found.")
    from django.shortcuts import render

    return render(
        request, "error.html", {"message": "That page could not be found."}, status=404
    )


handler404 = not_found
