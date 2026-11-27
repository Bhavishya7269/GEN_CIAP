"""Export the HTTP contract. Endpoint paths and allowed methods come from Django."""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "campus.settings")
import django

django.setup()
from campus.hooks import TOPICS
from campus.rest import SCOPES
from campus.routes import ROUTES


def obj(fields, required=None):
    return dict(
        type="object",
        properties=fields,
        required=list(fields) if required is None else required,
    )


def array(items):
    return dict(type="array", items=items)


def ref(name):
    return {"$ref": "#/components/schemas/" + name}


def media(schema):
    return {"application/json": {"schema": schema}}


STRING = {"type": "string"}
INTEGER = {"type": "integer"}
DATETIME = {"type": "string", "format": "date-time"}
BOOLEAN = {"type": "boolean"}
event = dict(
    title=STRING,
    description=STRING,
    starts_at=DATETIME,
    deadline=DATETIME,
    venue=STRING,
    category=STRING,
    capacity={"type": "integer", "minimum": 1},
)
key = dict(
    id=INTEGER,
    name=STRING,
    scopes=array({"type": "string", "enum": list(SCOPES)}),
    status={"type": "string", "enum": ["active", "revoked"]},
    created_at=DATETIME,
    last_used={"type": ["string", "null"], "format": "date-time"},
)
sub = dict(
    url={"type": "string", "format": "uri"},
    events=array({"type": "string", "enum": list(TOPICS)}),
)
schemas = {
    "EmailLog": obj(
        dict(
            id=INTEGER,
            type=STRING,
            status=STRING,
            attempts=INTEGER,
            recipient=STRING,
            error_message=STRING,
            created_at=DATETIME,
            sent_at={"type": ["string", "null"], "format": "date-time"},
        )
    ),
    "EventInput": obj(dict(event, location_url=STRING), list(event)),
    "EventPatch": obj(dict(event, location_url=STRING), []),
    "Event": obj(
        dict(
            event,
            id=INTEGER,
            cancelled=BOOLEAN,
            location_url=STRING,
            image_url=STRING,
            image_alt=STRING,
            image_source={"type": "string", "enum": ["uploaded", "ai", "fallback"]},
        )
    ),
    "KeyInput": obj({"name": STRING, "scopes": key["scopes"]}),
    "Key": obj(key),
    "IssuedKey": obj(dict(key, key=STRING)),
    "SubscriptionInput": obj(sub),
    "Subscription": obj(dict(sub, id=INTEGER)),
    "IssuedSubscription": obj(dict(sub, id=INTEGER, signing_secret=STRING)),
    "ChatInput": {
        "oneOf": [
            obj({"message": STRING}),
            obj({"confirmation": STRING, "confirm": {"const": True}}),
        ]
    },
    "Chat": obj(dict(answer=STRING, source=STRING, confirmation=STRING), ["answer"]),
    "Notice": obj(
        dict(id=INTEGER, event_id=INTEGER, message=STRING, created_at=DATETIME)
    ),
    "Registrant": obj(dict(id=INTEGER, name=STRING, email=STRING)),
    "Log": obj(
        dict(
            delivery_id=INTEGER,
            delivery__state=STRING,
            status={"type": ["integer", "null"]},
            response=STRING,
            elapsed_ms=INTEGER,
            created_at=DATETIME,
        )
    ),
    "WebhookPayload": obj(
        dict(
            id={"type": "string", "format": "uuid"},
            event=STRING,
            created_at=DATETIME,
            data={"type": "object"},
        )
    ),
    "Error": obj({"data": {"type": "null"}, "error": obj({"message": {}})}),
}
# summary, scope, request schema, response schema, success code
ops = {
    "Health.get": (
        "Check database health",
        "public",
        None,
        obj({"status": STRING}),
        200,
    ),
    "EventList.get": (
        "Search calendar events",
        "public",
        None,
        array(ref("Event")),
        200,
    ),
    "EventDetail.get": ("Read an event", "public", None, ref("Event"), 200),
    "EventList.post": (
        "Publish an event",
        "events:write",
        ref("EventInput"),
        ref("Event"),
        201,
    ),
    "EventDetail.patch": (
        "Change selected event fields",
        "events:write",
        ref("EventPatch"),
        ref("Event"),
        200,
    ),
    "EventDetail.put": (
        "Replace event details",
        "events:write",
        ref("EventInput"),
        ref("Event"),
        200,
    ),
    "EventDetail.delete": (
        "Cancel an event and notify its registrants",
        "events:write",
        None,
        None,
        204,
    ),
    "Seat.post": (
        "Reserve a seat for the authenticated principal",
        "registration:write",
        None,
        obj(
            dict(
                event_id=INTEGER,
                registered=BOOLEAN,
                confirmation_sent=BOOLEAN,
                reminder_sent=BOOLEAN,
            )
        ),
        201,
    ),
    "Seat.delete": (
        "Release the authenticated principal's seat",
        "registration:write",
        None,
        None,
        204,
    ),
    "Mine.get": (
        "List my registrations",
        "registration:read",
        None,
        array(ref("Event")),
        200,
    ),
    "Notifications.get": (
        "List my notifications",
        "notices:read",
        None,
        array(ref("Notice")),
        200,
    ),
    "EmailLogs.get": (
        "List event email logs (organizers)",
        "email_logs:read",
        None,
        array(ref("EmailLog")),
        200,
    ),
    "AdminEmailLogs.get": (
        "List all email logs with optional filters (organizers)",
        "email_logs:read",
        None,
        array(ref("EmailLog")),
        200,
    ),
    "ResendConfirmation.post": (
        "Resend confirmation email for a registration (organizers)",
        "events:write",
        None,
        obj(dict(email_log_id=INTEGER, status=STRING)),
        200,
    ),
    "Registrants.get": (
        "List event registrants",
        "registrants:read",
        None,
        array(ref("Registrant")),
        200,
    ),
    "Announce.post": (
        "Send an in-app announcement",
        "events:write",
        obj({"message": STRING}),
        obj({"sent": INTEGER}),
        200,
    ),
    "Keys.get": (
        "List application keys",
        "organizer session",
        None,
        array(ref("Key")),
        200,
    ),
    "Keys.post": (
        "Issue a key and display its value once",
        "organizer session",
        ref("KeyInput"),
        ref("IssuedKey"),
        201,
    ),
    "Revoke.delete": ("Revoke a key", "organizer session", None, None, 204),
    "Rotate.post": (
        "Replace an active key's credential",
        "organizer session",
        None,
        ref("IssuedKey"),
        200,
    ),
    "Hooks.get": (
        "List owned webhook subscriptions",
        "hooks:manage",
        None,
        array(ref("Subscription")),
        200,
    ),
    "Hooks.post": (
        "Subscribe an approved callback",
        "hooks:manage",
        ref("SubscriptionInput"),
        ref("IssuedSubscription"),
        201,
    ),
    "HookDetail.delete": ("Disable a subscription", "hooks:manage", None, None, 204),
    "HookTest.post": (
        "Send a signed test delivery",
        "hooks:manage",
        None,
        obj(dict(delivery_id=INTEGER, state=STRING)),
        201,
    ),
    "Logs.get": (
        "Inspect delivery attempts",
        "hooks:manage",
        None,
        array(ref("Log")),
        200,
    ),
    "Chat.post": (
        "Ask the assistant or confirm a proposed registration",
        "student session",
        ref("ChatInput"),
        ref("Chat"),
        200,
    ),
    "Description.post": (
        "Draft editable event copy",
        "ai:description",
        obj({"keywords": STRING}),
        obj(dict(description=STRING, source=STRING)),
        200,
    ),
    "GenerateImage.post": (
        "Generate AI cover image for an event (with optional category override)",
        "events:write",
        obj({"category": STRING}, []),
        obj(
            dict(
                image_url=STRING,
                image_alt=STRING,
                image_source=STRING,
                source=STRING,
                message=STRING,
            ),
            ["image_url", "image_alt", "image_source", "source"],
        ),
        201,
    ),
}
spec = {
    "openapi": "3.1.0",
    "info": {
        "title": "College Event Registration and Notification System",
        "version": "1.0.0",
    },
    "servers": [{"url": "/api/v1"}],
    "components": {
        "schemas": schemas,
        "securitySchemes": {
            "ApiKey": {"type": "apiKey", "in": "header", "name": "X-API-Key"},
            "Session": {
                "type": "apiKey",
                "in": "cookie",
                "name": "sessionid",
                "description": "Web session. Unsafe requests need X-CSRFToken.",
            },
        },
    },
    "paths": {},
}
errors = {
    400: "Malformed JSON",
    401: "Missing, invalid or revoked credential",
    403: "Insufficient privilege or CSRF failure",
    404: "Resource missing",
    405: "Unsupported method",
    409: "State conflict",
    415: "Unsupported media type",
    422: "Validation failed",
    429: "Rate limit exceeded",
    500: "Internal error",
}
for route, view in ROUTES:
    path = "/" + route.replace("<int:pk>", "{pk}")
    spec["paths"][path] = {}
    for method in ("get", "post", "put", "patch", "delete"):
        if not hasattr(view, method):
            continue
        name = view.__name__ + "." + method
        summary, scope, body, result, code = ops[name]
        security = [{}] if scope == "public" else [{"Session": []}]
        if scope != "public" and "session" not in scope:
            security.append({"ApiKey": []})
        op = {
            "operationId": name.replace(".", "_"),
            "summary": summary,
            "description": "Access: " + scope,
            "security": security,
            "parameters": [],
            "responses": {},
        }
        if "{pk}" in path:
            op["parameters"].append(
                {"in": "path", "name": "pk", "required": True, "schema": INTEGER}
            )
        if result and result.get("type") == "array":
            op["parameters"].append(
                {
                    "in": "query",
                    "name": "page",
                    "schema": {"type": "integer", "minimum": 1, "default": 1},
                }
            )
        if name == "EventList.get":
            op["parameters"].append({"in": "query", "name": "q", "schema": STRING})
        if body:
            op["requestBody"] = {"required": True, "content": media(body)}
        response = {"description": summary}
        if result:
            envelope = {"data": result, "error": {"type": "null"}}
            if result.get("type") == "array":
                envelope["meta"] = obj(dict(page=INTEGER, pages=INTEGER, total=INTEGER))
            response["content"] = media(obj(envelope))
        op["responses"][str(code)] = response
        for status, desc in errors.items():
            op["responses"][str(status)] = {
                "description": desc,
                "content": media(ref("Error")),
            }
        spec["paths"][path][method] = op
# Reuse common error responses throughout the published artifact.
components = spec["components"]["responses"] = {}
for code, desc in errors.items():
    components["Error" + str(code)] = {
        "description": desc,
        "content": media(ref("Error")),
    }
for methods in spec["paths"].values():
    for op in methods.values():
        for code in errors:
            op["responses"][str(code)] = {
                "$ref": "#/components/responses/Error" + str(code)
            }
(ROOT / "docs/openapi.json").write_text(json.dumps(spec, indent=2) + "\n")
