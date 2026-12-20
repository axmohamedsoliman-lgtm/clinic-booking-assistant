# Clinic Companion

A bilingual English/Arabic clinic assistant built around a fictional clinic. It searches
clinic-provided PDFs, text files, and Markdown; answers with citations; shows actual
available appointment slots; and only books after a patient explicitly confirms.

This is an educational prototype, not a medical system. Do not upload real patient
records or use it for diagnosis, treatment, or emergency advice. When enabled, the
configured AI provider receives chat messages and retrieved document excerpts; use
only documents approved for that provider. The demo has no user authentication and
is intended to run on your own machine at `127.0.0.1`, not to be exposed to the public
internet or used with real patient information.

## Run locally

Requires Python 3.11 or newer. From this folder, in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

The example `.env` is configured for Gemini's OpenAI-compatible endpoint. If a key has
been exposed, revoke it and create a replacement first. Open `.env` locally and set
`AI_API_KEY` to that replacement; do not paste it into chat or commit `.env`. The key
is sent to Google as the API authorization header when you send a prompt. Chat messages
and retrieved document excerpts are also sent to the configured model.

```dotenv
AI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
AI_API_KEY=your_new_key_here
AI_MODEL=gemini-3.8-flash
AI_EMBEDDING_MODEL=
```

The empty embeddings setting keeps document retrieval local using SQLite full-text
search. Enable semantic retrieval only after selecting an embeddings model supported
by your provider. For another OpenAI-compatible service, change `AI_BASE_URL`,
`AI_MODEL`, and (if supported) `AI_EMBEDDING_MODEL`. Restart the server after changing
`.env`.

Start the app:

```powershell
python -m uvicorn app.main:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Upload
[`sample_data/clinic-guide.md`](sample_data/clinic-guide.md) from the sidebar to try a
grounded clinic-information question. Ask about available appointments, then confirm
the displayed patient and time details to create a booking. API docs are at
[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

Try these prompts after configuring the key:

- `What are the clinic's opening hours?` — should answer from the uploaded guide and
  show a source excerpt.
- `I want to book the next available dermatology appointment.` — should propose a
  real open slot. Enter demo patient details and explicitly confirm to book it.
- `ما مواعيد عمل العيادة؟` — Arabic answer grounded in the same guide.

Without a provider key, the UI and schedule remain usable, but AI chat returns a clear
setup message rather than pretending to answer. The `/api/health` endpoint indicates
whether live AI is configured.

## Tests

```powershell
python -m pytest
```

The tests cover document validation and retrieval, API contracts, streaming responses,
and the confirmation gate/idempotency for appointment bookings. Model calls are mocked
in unit tests; a live provider key is needed to verify real model responses.

## How it works

- FastAPI validates requests, uploads and serves the chat UI.
- SQLite stores doctors, slots, documents, extracted chunks, proposals, and bookings.
- SQLite FTS5 powers keyword retrieval. If an embeddings model is configured, cosine
  similarity and reciprocal-rank fusion add semantic retrieval.
- The model receives retrieved excerpts and real open slots, and returns a constrained
  JSON response. Returned citations are checked against retrieved source IDs.
- Booking proposals expire after ten minutes. A transaction and a unique slot
  constraint prevent double-booking; confirmation is the only operation that creates
  an appointment.
- The browser UI uses Server-Sent Events, renders sources and confirmation cards, and
  supports English and Arabic.
