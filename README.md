# College Event Registration and Notification System

A standalone university practical for student event registration, organizer announcements, a Gemini event assistant and signed integration webhooks. This repository, database and credentials belong to this application.

- **CIA-P Project Report:** [docs/CIA-P-Report.md](docs/CIA-P-Report.md) (USN: `2102608901`)
- **Live Website:** https://genai-ciap-events.vercel.app

Django serves the accessible HTML interface and versioned JSON API together, so a beginner needs one server and no frontend build. SQLite works offline for the demo. Dedicated Neon PostgreSQL supplies durable storage and database access controls on Vercel.

## Run locally

Use Python 3.12 (also tested locally on 3.14). In this directory:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/setup_env.py
python manage.py migrate
python manage.py seed_events
python manage.py runserver 127.0.0.1:8071
```

For the prepared checkout the dependencies, environment and seed already exist. After updating, run `.venv/bin/python manage.py migrate` against the intended database before restarting with `.venv/bin/python manage.py runserver 127.0.0.1:8071`. On Windows, activate with `.venv\Scripts\activate`. Open http://127.0.0.1:8071/. Seed runs preserve existing sample events.

Create one student account and one organizer account through **Create account**, using separate browser profiles. Grant organizer privileges from a terminal connected to this project database:

```sh
python manage.py make_organizer organizer@example.test
```

Use the email actually registered. Refresh the organizer page. Organizer access is granted only through the management command. Student event pages use EVENT_TIMEZONE. Organizer date inputs without an offset use UTC. The REST API accepts ISO 8601 offsets.

### Student account registration

Students enter one email address, their department and year, and an age from 12 to 120. After signup, open the verification email within 24 hours and enter the signup password to finish signing in. Signing in again after one minute requests another link. Existing active accounts keep their passwords and can continue using their email or legacy username.

Verification and password recovery use the existing notification sender. Set `APP_BASE_URL` to the public HTTPS production origin so emailed links open on the correct site. Recovery links expire after 15 minutes. Completing a reset also verifies a pending account. Apply `python manage.py migrate` before releasing the account changes. Existing profile ages stay empty until supplied.

## Features and data

- The common chronological calendar supports search by title, description, venue and category. Student profiles never affect search or ordering. Each student sees only their own registrations and feed.
- Registration and organizer changes serialize on the same event. PostgreSQL uses row locks, SQLite immediate write transactions. A database uniqueness constraint prevents duplicate seats. Cancelled events retain their roster and status for audit.
- Organizers create, update and cancel events, view registrants and send in-app announcements. Confirmation, event updates, event cancellations and reminders use the notification writer. Personal withdrawal uses an immediate template. Event emails share the registration service and the durable email outbox described below.
- Gemini proposes a database lookup or a registration through function declarations. The server renders factual answers from its own records. A registration proposal yields a single-use, five-minute token bound to the user and event. The student must click **Confirm my registration**. Seat availability is checked again at confirmation.
- The server sends public calendar facts and a length-limited question to Gemini. It omits account records, rosters and registration history and redacts common email/phone patterns and the student's profile name. Students should enter event questions only. Free-tier provider terms apply to submitted text.
- Description suggestions enter an editable draft. Organizers review before saving. The notification writer constrains phrasing and inserts dates, venue and event title from the database. Missing credentials, quota responses and timeouts use local calendar or template fallbacks. For an offline booking demo type **Register me for Campus Code Jam** exactly, then confirm.
- Session records, confirmation challenges, counters, webhook deliveries, attempts and reminder receipts persist in the database. Each webhook subscription belongs to its issuing organizer. Student endpoints bind to the authenticated principal. An external key acts as its issuing organizer and receives only its selected scopes.

## Configuration

Use the ignored project-local `.env` for development. On Vercel enter the corresponding values in the project's **Environment Variables** settings. Never upload the local file, database, receiver secret or generated API keys.

| Variable | Purpose |
|---|---|
| DJANGO_SECRET_KEY | Random Django secret generated by setup. Use a fresh production value. |
| DATABASE_URL | Empty selects local SQLite. Hosting requires a dedicated Neon PostgreSQL URL with SSL. |
| ALLOWED_HOSTS | Comma-separated hostnames, without scheme or spaces. Include the production domain. |
| GEMINI_API_KEY | New API key for this application's Gemini project. Leave empty for offline fallback. |
| GEMINI_MODEL | Defaults to gemini-3.1-flash-lite. |
| WEBHOOK_SECRET | Random signing master generated by setup. Keep stable. Replacing it changes every derived subscription secret. |
| WEBHOOK_HOSTS | Exact approved receiver hostnames separated by commas. Empty disables new callback destinations. |
| CRON_SECRET | Random bearer secret shared by the daily Vercel job and five-minute external email scheduler. Generated by setup. |
| LOCAL_WEBHOOK_DEMO | Set to 1 for the fixed loopback sample receiver. Disabled on Vercel. |
| CAMPUS_TEST_DATABASE_URL | Optional disposable PostgreSQL test database. Leave blank for isolated SQLite tests. |
| RECEIVER_SECRET | Local sample receiver only. Copy the subscription signing secret displayed once. |

Generate each new production secret independently with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Store it directly in your private configuration. Vercel supplies the VERCEL, VERCEL_URL and VERCEL_PROJECT_PRODUCTION_URL system variables.

### Enable Gemini

1. In [Google AI Studio API keys](https://aistudio.google.com/api-keys), create or select a **new project dedicated to this app**. Generate its own free-tier key. Avoid linking an existing billed project.
2. Set GEMINI_API_KEY in the project's private environment, then restart the server.
   - **Text generation**: `gemini-2.0-flash-lite` (default, free tier).
   - **Image generation**: `imagen-3.0-fast-generate-001` (free tier, called directly via official Google REST API). Verify image generation documentation and model availability at [Google AI Image Generation](https://ai.google.dev/gemini-api/docs/image-generation).
3. Ask the assistant where an existing event takes place. On the organizer form, generate an AI draft description or an AI cover image and check the reported source. The app calls Google's official REST endpoints directly with the `x-goog-api-key` header and sensible timeouts (8s for chat/notice, 15s for draft descriptions, 20s for image generation).
4. **Fallback guarantee**: If Gemini hits a 429 rate limit, times out, or has no API key configured, the system automatically falls back to deterministic local templates and category-themed SVG poster illustrations so no broken image or empty text is ever shown.

### Event Categories & Cover Images

Category visual styles, scene guides, colors, and icons are defined in one file: `campus/event_themes.py`.

| Category | Visual Scene Guide |
|---|---|
| `Tech` | Glowing circuits, laptops, code, futuristic blue/teal tones |
| `Hackathon` | Teams at laptops late at night, neon, energy drinks, countdown clock motif |
| `Workshop` | Hands-on learning, whiteboard, tools, a small group at a table, warm bright tones |
| `Cultural` | Traditional patterns, colorful costumes and stage lights, festive warm colors, no identifiable real people |
| `Music` | Stage, instruments, spotlights, sound waves |
| `Dance` | Dancers in motion shown as silhouettes, stage lights |
| `Sports` | Field, ball, medals, motion lines, energetic green/orange tones |
| `Seminar` | Podium, projector screen, audience seats, calm professional tones |
| `Competition` | Trophy, podium, spotlight, bold gold tones |
| `Social/Fest` | Lights, balloons, confetti, stalls, party mood |
| `Other` | Neutral festive poster style |

**Image Selection Priority:** `uploaded` (admin upload) → `ai` (Gemini `imagen-3.0-fast-generate-001` from category scene + title + description) → `fallback` (original SVG poster for that category).

**Optional Free Storage Bucket Setup:**
- **Vercel Blob:** In Vercel → **Storage → Create Database → Blob**, connect to your project (sets `BLOB_READ_WRITE_TOKEN` automatically).
- **Supabase Storage:** Create a public bucket named `event-images` in Supabase, then set `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, and `SUPABASE_BUCKET=event-images` in `.env` / Vercel.
- If neither is configured, images are stored safely in the database and served via `/events/{id}/image.png` with 24-hour caching.

## API

The [OpenAPI 3.1 contract](docs/openapi.json) covers all 26 documented operations, authentication, request and response schemas, scopes and status codes. It is also served at `/api/v1/openapi.json`, and an interactive Swagger UI is available directly in the browser at `/api/v1/docs/`. To regenerate after changing the API, run `python scripts/export_openapi.py`.

Public reads require no credential. A supplied invalid key always fails. For external integrations an organizer opens **Integrations**, selects scopes and creates a named key. Copy the displayed value once. Store it as a secret in the calling application. Only its SHA-256 digest is persisted. Rotation immediately invalidates the old value. The dashboard supports revocation, and the list API exposes status, scopes, creation and last use. Key administration and chat require a web session. Session writes require the CSRF cookie and X-CSRFToken header. A supplied X-API-Key takes precedence over cookies.

```sh
BASE=http://127.0.0.1:8071/api/v1
curl "$BASE/health/"
curl "$BASE/events/?q=design&page=1"
# Set CAMPUS_KEY privately in this shell to a new key with the indicated scope.
curl -H "X-API-Key: $CAMPUS_KEY" "$BASE/me/registrations/"
curl -X POST -H "X-API-Key: $CAMPUS_KEY" "$BASE/events/1/registration/"
curl -X DELETE -H "X-API-Key: $CAMPUS_KEY" "$BASE/events/1/registration/"
# Admin AI cover image generation (requires events:write scope or staff session)
curl -X POST -H "X-API-Key: $CAMPUS_KEY" "$BASE/events/1/generate-image/"
```

Use registration:read and registration:write for these examples. Use the paths as documented. The email log and internal scheduler routes omit the trailing slash. List responses contain data, error and meta with page, pages and total; page size is 12. Success data is an object or array. Errors use `{"data":null,"error":{"message":"..."}}`; validation may provide field-specific detail.

| Status | Meaning |
|---|---|
| 200 / 201 / 204 | Read or update succeeded / resource created / successful deletion with empty body |
| 400 / 422 | Malformed JSON / invalid fields or confirmation |
| 401 / 403 | Missing, invalid or revoked credential / insufficient scope, role or CSRF |
| 404 / 405 / 415 | Missing resource or page / unsupported method / unsupported media type |
| 409 | Duplicate registration, full or closed event, or expired/used confirmation |
| 429 | Per-key limit of 60 calls/minute or per-account AI limit of 12 calls/minute; inspect Retry-After |
| 500 | Internal error; inspect server logs |

### Webhook demonstration

1. For a fully local demo, set LOCAL_WEBHOOK_DEMO=1 in .env, restart the app, and use exactly http://127.0.0.1:8090/events as the callback. For deployment, run an HTTPS receiver under a hostname you control. For the included demo, point a dedicated HTTPS reverse proxy or tunnel at 127.0.0.1:8090. Put its hostname in WEBHOOK_HOSTS and restart the app. For remote receivers, public HTTPS on port 443 is required; redirects are not followed.
2. Create a subscription in **Integrations** or use a key with hooks:manage:

```sh
curl -X POST "$BASE/webhooks/" -H "X-API-Key: $CAMPUS_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://receiver.example.edu/events","events":["event.created","registration.created"]}'
```

3. Save the returned signing_secret as RECEIVER_SECRET in the receiver's ignored .env. Start `python scripts/receiver.py`. Click **Test**, then **Logs** or call `POST /api/v1/webhooks/{id}/test/` and `GET /api/v1/webhooks/{id}/logs/`.
4. Subscribe to any of event.created, event.updated, event.cancelled, registration.created, registration.cancelled, reminder.due, email.sent and email.failed. Test deliveries use webhook.test. Verify the HMAC over the **exact raw bytes** before parsing JSON:

```json
{"id":"f8e39f3c-1bdf-4828-97b9-b70ea6609ab1","event":"registration.created","created_at":"2026-11-26T10:00:00+00:00","data":{"event_id":1,"student_id":7,"title":"Design for Everyone","starts_at":"2026-12-05T10:00:00+00:00","venue":"Studio 2"}}
```

The X-Webhook-Signature header is sha256= followed by the lowercase HMAC-SHA256 hex digest. The receiver returns 2xx after accepting a delivery. Consumers should deduplicate by payload ID. Delivery is at-least-once. Each attempt records its start, elapsed milliseconds, HTTP status and up to 512 response characters. Transport errors record their class. Never return credentials in a callback response. Test creation returns 201 with **state** indicating sent, pending or failed.

The mutation and outbox insertion share a transaction. One due delivery can run immediately after commit; additional deliveries persist. Failed attempts become eligible after exponential backoff. The daily batch retries due work, capped at five completed attempts per delivery. In a local demo run `python manage.py maintain` after the due time. The same daily job creates upcoming-event reminders once per registration. Bounded batches suit a small practical; overflow waits for a later invocation.

## Deploy to Vercel Hobby with a dedicated Neon database

1. Create a **new Neon Free project** solely for this application. Copy its PostgreSQL connection string with sslmode=require. Keep the database private and use a dedicated server role. The migration creates access policies for the role that runs it. Use that same role for the app. Use a role without BYPASSRLS or superuser privileges. Do not share that role with students.
2. Back up the local .env privately if you want to switch back to SQLite later. Set DATABASE_URL in the project's ignored .env to the **new** database. Run `python manage.py migrate` and `python manage.py seed_events` from your terminal once. The access-control migration revokes public table privileges and enables and forces RLS on application, auth and session tables. Web roles and ownership checks are enforced by Django.
3. Create a new private Git repository for this app. Check `git status --short` and `git check-ignore .env campus.sqlite3`. Commit and push only this project to the new remote. Alternatively use the Vercel CLI from this folder and link a new project.
4. In Vercel choose **Add New → Project**, import that repository, use the repository root and the **Django** framework preset. Keep default build/output settings. Vercel discovers manage.py and campus.wsgi.application. The repository selects Python 3.12 and supplies requirements.txt and vercel.json. Templates, styles and browser scripts are bundled together.
5. Add the production environment variables above, including the Neon URL, Gemini key, independent Django/webhook/cron secrets and receiver allowlist. Set ALLOWED_HOSTS to your assigned production hostname. Keep Vercel system environment variables enabled. Deploy or redeploy after changing variables. Only point a production deployment at the production database.
6. Visit /api/v1/health/, /api/v1/events/ and /api/v1/openapi.json on your deployment. Sign up the organizer on the deployed domain; run make_organizer locally against the new Neon database. Verify registration, a live Gemini draft and a signed callback using the faculty script.
7. The single Vercel Cron schedule in vercel.json calls /internal/maintenance/ daily at 05:00 UTC. Configure CRON_SECRET so Vercel sends Authorization: Bearer automatically. Set the Python function's maximum duration to at least 60 seconds in project settings. The maintenance job uses a bounded batch. The five-minute external email schedule is configured separately below.

[Vercel Django deployment](https://vercel.com/docs/frameworks/full-stack/django) · [Vercel Cron](https://vercel.com/docs/cron-jobs) · [Neon connection guide](https://neon.com/docs/connect/connect-from-any-app)

## Verification and faculty review

```sh
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test campus
```

The suite uses disposable database records and simulated upstream failures. It exercises signup, login, CSRF, organizer access, seat constraints, private feeds, authorization scopes, rate limits, rotate/revoke, webhook signatures and retries, AI confirmation ownership and replay, event CRUD and reminder deduplication. Live credentials are configured by the project owner. See [Faculty demo](docs/demo.md).

Source layout: campus/models.py and migrations/ define the schema; services.py owns registration transactions; rest.py and routes.py implement the API; ai.py calls Gemini; hooks.py and jobs.py handle delivery and maintenance. templates/ contains the UI. scripts/ contains environment setup, OpenAPI export and the sample receiver.

## Event email setup

### Gmail sender

1. Choose a personal Gmail mailbox for Campus Calendar. Gmail SMTP accepts external recipients and works with the mailbox address as the sender. Enable **Google Account → Security → 2-Step Verification**.
2. Open **App passwords**, create one called **Campus Calendar**, and copy the generated password into the private `SMTP_PASS` setting. Remove display spaces. Some managed accounts disable App Passwords. [Google App Passwords](https://support.google.com/accounts/answer/185833)
3. In local `.env` and Vercel **Settings → Environment Variables → Production**, set the values below. Use the same Gmail address for `EMAIL_FROM_ADDRESS` and `SMTP_USER`. Set `GEMINI_API_KEY` and `GEMINI_MODEL` to enable generated text. An unavailable model falls back to a local line. [Gmail SMTP connection settings](https://developers.google.com/workspace/gmail/imap/imap-smtp)

   | Variable | Value |
   |---|---|
   | EMAIL_PROVIDER | `gmail`. Use `smtp` with another authenticated TLS relay and its host, port and credentials. |
   | EMAIL_FROM_NAME | `Campus Calendar` |
   | EMAIL_FROM_ADDRESS, SMTP_USER | The sending Gmail address |
   | SMTP_PASS | The App Password |
   | SMTP_HOST, SMTP_PORT | `smtp.gmail.com`, `587` (STARTTLS). Port `465` uses implicit TLS. |
   | APP_BASE_URL | The production HTTPS origin, or `http://127.0.0.1:8071` locally |
   | CRON_SECRET | The existing high-entropy scheduler secret. New local installs generate one with `python scripts/setup_env.py`. |
   | EVENT_TIMEZONE | `Asia/Kolkata`, or another IANA time zone |
   | EMAIL_DAILY_LIMIT | `450` for the dedicated Gmail sender. Lower it to leave room for other mailbox activity. |

4. Apply `python manage.py migrate` using the intended database and app role before switching traffic to the new code. Restart locally or redeploy on Vercel after setting the variables. Existing seats participate in future reminders. Historical confirmations are not replayed. The Django migration works on SQLite and PostgreSQL. The [equivalent PostgreSQL SQL](docs/event_email_notifications.postgresql.sql) is supplied for review or DBA-managed deployment. Apply the schema once. If a DBA applied the entire SQL on a database already at campus 0005, record it with `python manage.py migrate campus 0006 --fake`.
5. Sign in as an organizer with a valid account email. Open **Organizer Hub → Email logs**, select an event, and click **Send test email to myself**. The recipient comes from the signed-in account. Check the HTML, calendar attachment, and registration link in your mail client. A preview does not reserve a seat.

### Five-minute scheduler on cron-job.org

1. Deploy the app at a stable public HTTPS origin with persistent PostgreSQL. Keep the existing Vercel daily maintenance job for in-app reminders and signed webhook retries. Set the Vercel function duration to at least 60 seconds.
2. Sign in to the [cron-job.org console](https://console.cron-job.org/), open **Cronjobs → Create cronjob**, and name it **Campus event emails**.
3. In **URL**, enter `https://YOUR-PRODUCTION-HOST/api/v1/cron/send-reminders` (or `/api/v1/internal/send-reminders`), replacing the host. Choose **Every 5 minutes** (`*/5 * * * *`). Both `GET` and `POST` are supported on `/api/v1/cron/send-reminders`.
4. In **Advanced**, set the request method to **POST**. Leave the body empty. Add a custom header named `Authorization` with value `Bearer YOUR_CRON_SECRET`. Replace the placeholder with the production secret, keeping the space after Bearer. Leave HTTP Basic authentication off.
5. Enable and save the job. Use **Test run** and check **History** for HTTP 200 and a JSON `data.processed` count. Zero means no attempts were made. HTTP 401 indicates a mismatched or missing secret. HTTP 429 with `Retry-After: 30` means an authenticated run just started. Wait 30 seconds before another manual test. The service supports custom headers, POST requests and five-minute intervals. [Scheduler FAQ](https://cron-job.org/en/faq/)

### Local verification

From this checkout, these commands select local SQLite even if the private environment file points to a hosted database. Activate the project environment first.

```sh
cd "$HOME/Desktop/GenAI CIA"
source .venv/bin/activate
export DATABASE_URL=
python scripts/setup_env.py
python manage.py migrate
python manage.py seed_events
python manage.py test campus
python manage.py runserver 127.0.0.1:8071
```

For PostgreSQL concurrency tests, set `CAMPUS_TEST_DATABASE_URL` to a disposable PostgreSQL connection with permission to create a test database, then run `python manage.py test campus`. The default test suite uses temporary SQLite and disables external mail and Gemini.

Create an event starting 20–30 minutes from now with an open registration deadline and register a student. From a second terminal in the checkout, run this once to exercise the actual local HTTP endpoint using the secret in the local environment file.

```sh
.venv/bin/python - <<'PY'
from dotenv import dotenv_values
from urllib.request import Request, urlopen
secret = dotenv_values(".env")["CRON_SECRET"]
req = Request("http://127.0.0.1:8071/api/v1/internal/send-reminders",
              method="POST", headers={"Authorization": "Bearer " + secret})
with urlopen(req, timeout=35) as response:
    print(response.status, response.read().decode())
PY
```

The scheduler claims each email in the database. A reminder becomes eligible at the inclusive 30-minute boundary and expires at event start. The worker checks eligibility again immediately before submitting the message body. With capacity available, polling every five minutes typically submits it 25–30 minutes before the start. Late registrations use the next run. Provider delays, limits, and backlogs affect mailbox arrival. Each run selects at most eight messages and stops starting attempts after twelve seconds. SMTP operations and the Gemini request use short timeouts.

Booking commits a durable confirmation and starts a bounded, best-effort first attempt after commit. Registration does not wait for the mail server. If a Vercel instance freezes, the scheduler recovers unclaimed or interrupted work. Definitive failures have up to three automatic attempts. A shared rolling 24-hour budget counts attempted submissions, including faculty previews. Gmail documents a personal sending limit of around 500 emails per day. Temporary provider limits pause the queue. A lost SMTP acknowledgement can mean the provider already accepted the email. Such rows are marked **Acceptance unknown** and require a check in the sender’s mail history before an organizer clicks **Resend**. [Gmail sending limits](https://support.google.com/mail/answer/22839)

**My activity** shows email status, the in-app feed and the reminder preference. **Organizer Hub → Email logs** shows masked addresses, counts, event and status filters, and failed sends. A reschedule creates a new reminder version and queues an update for current registrants. A cancellation queues a cancellation email and suppresses reminders. The project has no waitlist. Full events keep the existing registration conflict behavior.

**GET /api/v1/email-logs/** (with optional `?event_id=`, `?status=`, `?type=` filters) and **GET /api/v1/events/{id}/email-logs** return paginated masked logs for a staff session or an organizer key with `email_logs:read`. **POST /api/v1/registrations/{id}/resend-confirmation/** resends a confirmation email (requires `events:write`). Webhook topics `reminder.due`, `email.sent` and `email.failed` use the existing signed webhook delivery queue. Their data includes `email_log_id` / `registration_id`, `type`, `attempt` and the existing public event fields. A sent status means SMTP accepted the email. An organizer can inspect the stored provider receipt when the relay supplies one.
