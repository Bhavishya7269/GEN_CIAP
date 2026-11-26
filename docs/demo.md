# Faculty demonstration (about five minutes)

1. Open the shared calendar in two browser profiles. Sign in as a student in one and the dedicated organizer in the other. Search by venue and show the chronological results. Point out the eight seeded events.
2. As organizer, create a future event with capacity one. Generate a description from public keywords, review it and edit a sentence. Show the source indicator; a live Gemini key gives a Gemini draft.
3. As student, ask where the event is held. Ask the assistant to register you. Open My activity in another tab and verify no seat yet. Click the explicit confirmation and refresh My activity. Show the registration and confirmation. A second student sees the event as full. Cancel the reservation to release the seat.
4. Register again, then have the organizer open the roster, announce a room change and edit the venue. Check the student's notifications. Cancelling the event updates the calendar and notifies its registrants.
5. In Integrations issue a read-only key. Call the events endpoint, then try a scoped write to show 403. Rotate the key and repeat the original read to show 401. Open the OpenAPI document to inspect the contract.
6. With a dedicated receiver configured, create a subscription and run Test. Show the receiver's verified payload ID and the corresponding attempt log. Take the receiver offline, trigger another test, restore it and run maintenance after the retry due time. The payload ID stays the same across attempts.
7. Show the daily maintenance schedule, the database migrations and the test result. Use the hosted health endpoint when Vercel has been configured. Keep environment values and key creation responses off the projector.

Offline variant: use “Register me for Campus Code Jam” and the template description helper. The automated integration tests demonstrate retry and rate-limit handling without any external account. Distinguish offline fallback from a live Gemini call when presenting.
