from django.urls import path

from . import rest

# The route inventory also drives the downloadable OpenAPI document.
ROUTES = [
    ("health/", rest.Health),
    ("events/", rest.EventList),
    ("events/<int:pk>/", rest.EventDetail),
    ("events/<int:pk>/registration/", rest.Seat),
    ("events/<int:pk>/email-logs", rest.EmailLogs),
    ("email-logs/", rest.AdminEmailLogs),
    ("registrations/<int:pk>/resend-confirmation/", rest.ResendConfirmation),
    ("events/<int:pk>/registrants/", rest.Registrants),
    ("events/<int:pk>/announcements/", rest.Announce),
    ("events/<int:pk>/generate-image/", rest.GenerateImage),
    ("me/registrations/", rest.Mine),
    ("notifications/", rest.Notifications),
    ("ai/chat/", rest.Chat),
    ("ai/description/", rest.Description),
    ("keys/", rest.Keys),
    ("keys/<int:pk>/", rest.Revoke),
    ("keys/<int:pk>/rotate/", rest.Rotate),
    ("webhooks/", rest.Hooks),
    ("webhooks/<int:pk>/", rest.HookDetail),
    ("webhooks/<int:pk>/test/", rest.HookTest),
    ("webhooks/<int:pk>/logs/", rest.Logs),
]
urlpatterns = [path(route, view.as_view()) for route, view in ROUTES]
