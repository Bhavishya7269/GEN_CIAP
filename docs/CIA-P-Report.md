# S-VYASA Deemed to be University
**School of Engineering & Technology**  
**Department of Computer Science and Engineering (AIML)**  
**Subject:** Gen AI Applications (BTIN337) — Continuous Internal Assessment – Practical (CIA-P)

| Field | Details |
| :--- | :--- |
| **Name** | Bhavishya Sharma |
| **USN** | 2102608901 |
| **Topic** | Campus Events – College Event Registration and Notification System |
| **Live URL** | https://genai-ciap-events.vercel.app |

---

## 1. Abstract

Campus Events is a full-stack web application designed to streamline college event discovery, seat registration, and automated student notifications using Django, PostgreSQL, and Google Generative AI APIs. Built to replace scattered notices and manual sign-up sheets, the portal provides students with category-based event exploration, live countdowns, an AI-powered conversational assistant, and instant printable digital passes. Organizers receive a centralized hub to publish events, generate inclusive descriptions and custom cover posters using Gemini and Imagen, manage attendance rosters, and dispatch announcements. Account reliability is enforced through signed email verification, unique username-based authentication compatible with device password managers, age boundary checks (12–120 years), and transactional email delivery via the Brevo API. The system is deployed in production on Vercel (`https://genai-ciap-events.vercel.app`) backed by Neon PostgreSQL.

## 2. Methodology

The application follows a modular Django architecture backed by PostgreSQL in production (`dj-database-url`) and isolated SQLite during automated testing:

1. **Authentication & Verification Flow:** New users complete a 3-step signup (`01 Personal`, `02 Academic`, `03 Security`) capturing full name, single email address, validated age (`12–120`), optional department/year, unique username, and password (`>= 10` characters). Accounts remain inactive until the user opens a 24-hour cryptographically signed verification link sent to their email and completes password verification. Subsequent logins authenticate via username and password, supporting 30-day persistent sessions.
2. **Event Discovery & Atomic Booking:** Students browse categorized upcoming and trending events with live search and date filters. Seat reservations run inside database transactions (`transaction.atomic()`) enforcing positive capacity constraints, registration deadlines, and duplicate-booking prevention. Successful bookings issue a digital pass (`PASS #<id>`) with an `.ics` calendar attachment.
3. **Organizer & Notification Pipeline:** Staff organizers create/edit events, view utilization metrics and student directories, broadcast updates, and dispatch event reminders via a claim-locked email queue (`EmailLog`) with automatic retry handling.
4. **Responsive UI:** Custom CSS and vanilla JavaScript provide Ink-Black (dark) and Warm-Ivory (light) themes, 3-step registration, curated photographic category covers, and accessible reduced-motion animations.

## 3. API Discussion

The platform integrates external Generative AI and email APIs alongside an internal REST API (`/api/v1/`):

1. **Google Gemini Content Generation API (`gemini-2.0-flash-lite`):**
   - *Event Assistant (`chat`):* Uses Gemini Function Calling (`mode: "ANY"`) with structured tool declarations (`lookup` and `propose_registration`) so the model queries only approved calendar fields and never alters database state directly.
   - *AI Description Drafting (`draft`):* Generates concise, inclusive event descriptions (up to 60 words, `temperature: 0.1`, `maxOutputTokens: 800`) from organizer keywords, falling back cleanly to deterministic templates when offline.
   - *Notification Phrasing (`notice`):* Selects and validates notification wording strictly against server-defined template candidates.
2. **Google Imagen API (`imagen-3.0-fast-generate-001`):**
   - Generates 16:9 poster artwork (`generateImages`) tailored to each event category and stored as base64 image data, complemented by curated category photography (`/assets/covers/<slug>.jpg`) and SVG fallbacks (`/events/fallback-preview.svg`).
3. **Brevo Transactional Email API (`v3/smtp/email`) & Application REST API:**
   - Delivers verification, password reset, confirmation, update, and scheduled 30-minute reminder emails (`POST /api/v1/cron/send-reminders`). The application also exposes REST endpoints and OpenAPI/Swagger documentation (`/api/v1/docs/`) for programmatic event, registration, and webhook management.

## 4. Safety Utilised

1. **PII Redaction & Prompt-Injection Defense:** Before calling Gemini, `safe_text()` masks email addresses and phone numbers as `[redacted]` and student first names as `[student]`. System instructions explicitly treat user queries and database records as untrusted data and restrict Gemini responses to schema-enforced function calls and allowlisted notification templates.
2. **Human-in-the-Loop Confirmation:** The AI assistant can only *propose* a booking by issuing a single-use, 5-minute confirmation token (`secrets.token_urlsafe(32)`). Seat allocation occurs strictly on the server only after the student clicks Confirm.
3. **Image Generation Guardrails:** Imagen prompts enforce `"No text, no real people's faces"` alongside API parameters `safety_filter_level: "BLOCK_LOW_AND_ABOVE"` and `person_generation: "DONT_ALLOW"`.
4. **Application & Credential Security:** Account verification uses time-limited `django.core.signing` tokens; password resets store SHA-256 token digests; failed logins are rate-limited to 5 attempts per 5-minute window (HTTP `429`); email delivery logs store salted HMAC-SHA256 hashes rather than plaintext emails; and form/model constraints enforce CSRF protection, open-redirect checks, and age boundaries (`12–120`).

## 5. Conclusion and Future Scope

The Campus Events system successfully unifies traditional event management with guarded Generative AI workflows, automated email notifications, and secure verification in a responsive production web app validated by 41 automated tests. All faculty-reported issues—account verification, age validation, single email registration, username-based credential saving, and UI consistency—have been resolved and verified live.

**Future Scope:**
- Adding QR-code check-in scanning at event venues for real-time attendance marking.
- Supporting multi-organizer team roles, waitlist auto-promotion when seats free up, and personalized event recommendations based on student participation history.
- Adding real-time push notifications alongside scheduled email reminders.
