# NyayaDost (न्यायदोस्त)

**Legal notices, in language you actually speak.**

NyayaDost reads an Indian legal notice or FIR, removes the legalese, and turns it into a citizen-friendly plan: what the notice means, which date matters, what to do next, and where to get free legal help. It works in English, हिन्दी, मराठी, ગુજરાતી, தமிழ், తెలుగు, and বাংলা.

The app is built as a small, production-minded FastAPI service with a framework-free HTML/CSS/JavaScript frontend. It runs completely offline in demo mode, and uses Google Gemini for vision, translation, text-to-speech, and speech-to-text when an API key is configured.

> **Built for Build with Gemini: Pune Metro Edition (GDG Pune), under the Civic/Community theme.** A civic-document explainer: the same "read this official paper for me" problem that appears in rent notices, traffic challans, municipal letters, and metro penalties.

You can use the explainer without signing in. If you want to keep cases, deadlines, and documents, sign in with a mobile number and a one-time code. Saved data is encrypted at rest in Postgres and encrypted object storage, and you can export or delete it at any time.

> **Not legal advice.** NyayaDost explains documents in plain language. It is not a law firm. Verify important steps with a licensed advocate or your District Legal Services Authority (DLSA). The free national legal-aid helpline is **15100**.

---

## What is included

- **Notice analysis** — detects nine common Indian notice types and extracts the sender, notice date, amount, legal basis, and response deadline.
- **Citizen breakdown** — a plain-language summary, deadline cards with a live countdown, a printable checklist, a glossary, and a reply draft.
- **Seven Indian languages** — English, Hindi, Marathi, Gujarati, Tamil, Telugu, and Bengali, with native-script UI labels and localized summaries.
- **Four input paths** — paste text, upload a text-based PDF with an in-browser preview, photograph a printed or scanned notice, or dictate/upload audio. Gemini Vision reads the photo in any of the seven languages and hands the text to the same rulebook.
- **Downloadable samples** — two realistic PDF notices (cheque bounce and rent/eviction) are linked under the input panel so you can try the full flow without finding a document. The PDFs live in `static/samples/` and are regenerated with `scripts/make_sample_notices.py`.
- **Audio explanations** — Gemini TTS when configured; a labelled demo tone plus device speech synthesis in offline mode. The player supports play/pause, scrubbing, and 0.75×/1×/1.25× speeds.
- **NyayaGuide** — practical, notice-specific guides with steps, documents to keep, timelines, common mistakes, and warning signs.
- **Legal Aid Finder** — a demo DLSA directory covering 36 states and Union Territories, with eligibility, documents, and application steps.
- **Theme switching** — archival parchment light mode and an executive legal-chamber dark mode, saved in `localStorage`.
- **Defensive error handling** — every API route and every frontend fetch produces a short, citizen-friendly message instead of a stack trace.
- **Security headers** — CSP, `X-Content-Type-Options`, `X-Frame-Options`, referrer policy, permissions policy, request IDs, and no-store caching for API responses.
- **Phone OTP accounts** — a six-digit code signs you in with an HttpOnly session cookie. Numbers are stored as a keyed hash for lookup plus an encrypted copy for display.
- **Saved cases** — when you choose to save, the analysis, deadlines, and original document are stored against your account. You can mark deadlines done, download the original, export everything as JSON, or delete the account.
- **Encryption at rest** — notice text, case titles, analyses, phone numbers, and stored documents are encrypted with Fernet before they reach Postgres or the object store. Sensitive fields stay unreadable in a database dump.
- **Deletion policy** — deleting a case or account hides it immediately, keeps a 30-day grace period, then a background worker hard-deletes rows and stored objects. Old audit rows are de-identified.
- **Redis-backed limits and workers** — Redis provides shared sliding-window rate limits and an `arq` queue for OCR, background audio, SMS reminders, and the daily purge. Without Redis, the public explainer still works and limits fall back to per-process memory.
- **Scanned-PDF OCR** — image-only PDFs are queued for Tesseract OCR instead of being rejected. Text-based PDFs are still parsed in memory immediately.
- **Private by default** — unsaved uploads are parsed in memory and discarded. Nothing is written to Postgres or the object store unless you sign in and save.

NyayaDost is the FastAPI application in `server/`. The earlier standalone Sarvam prototype scripts were removed when the project moved to Gemini; they remain in git history if you need them.

---

## Quick start

### 1. Create and activate a virtual environment

```bash
python3 -m venv venv
source venv/bin/activate
```

On Windows PowerShell:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

### 2. Install dependencies

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 3. Configure the app

```bash
cp .env.example .env
```

The app starts without editing `.env`. Leave `GEMINI_API_KEY` empty to use the offline demo.

### 4. Run the server

```bash
python main.py
```

Open <http://127.0.0.1:8000/>.

For automatic reload during development:

```bash
uvicorn main:app --reload
```

`uvicorn server.main:app --reload` also works. The API documentation is at <http://127.0.0.1:8000/api/docs>.

### 5. Optional: enable accounts, saved cases, and workers

The explainer works without this step. Accounts and saved cases need Postgres, and background OCR / audio / reminders need Redis.

On macOS with Homebrew:

```bash
brew install postgresql@17 redis tesseract poppler
brew services start postgresql@17
brew services start redis

export PATH="/opt/homebrew/opt/postgresql@17/bin:$PATH"
createuser --encrypted --pwprompt nyayadost   # enter nyayadost when prompted
createdb --owner=nyayadost nyayadost
```

Check both services:

```bash
pg_isready -h 127.0.0.1 -p 5432
redis-cli ping        # PONG
```

The defaults in `.env.example` already point at:

```text
postgresql+psycopg://nyayadost:nyayadost@127.0.0.1:5432/nyayadost
redis://127.0.0.1:6379/0
```

Start the API in one terminal:

```bash
./venv/bin/python -m uvicorn server.main:app --host 127.0.0.1 --port 8000 --reload
```

Start the background worker in a second terminal, using the same `.env`:

```bash
./venv/bin/arq server.worker.WorkerSettings
```

The worker handles scanned-PDF OCR, background audio jobs, deadline SMS reminders, and the daily deletion purge. If the worker is not running, the explainer still works; only those background features are unavailable.

#### Encryption key

In development, an unset `APP_ENCRYPTION_KEY` creates a local key at `.dev_secret`. That key is git-ignored. For any shared or production database, generate a key once and store it safely:

```bash
./venv/bin/python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Put the value in `.env` as `APP_ENCRYPTION_KEY=...`. **Do not lose this key.** Existing encrypted rows and documents cannot be read without it, and a new key must not be used against an existing database.

#### OTP delivery

By default `SMS_PROVIDER=console` and the six-digit code is printed in the API response (development only) and in the server log. To send real SMS, set:

```text
OTP_DEV_MODE=false
SMS_PROVIDER=msg91
MSG91_AUTH_KEY=...
MSG91_SENDER_ID=...
MSG91_TEMPLATE_ID=...
```

Only enable `OTP_DEV_MODE` on a local development machine. The API never returns the code in production.

#### Object storage

`OBJECT_STORE=local` writes encrypted files under `data/objects/`. For an S3-compatible bucket (AWS S3, MinIO, Cloudflare R2), set `OBJECT_STORE=s3` and the `S3_*` values. Objects are encrypted by the app before upload, so the bucket only sees ciphertext.

### 6. Run the tests

```bash
./venv/bin/python -m unittest discover -s tests -v
./venv/bin/python scripts/smoke_test.py
```

The smoke test starts its own temporary server, exercises every API area, and shuts it down. To test a running instance instead:

```bash
./venv/bin/python scripts/smoke_test.py --base-url http://127.0.0.1:8000
```

### 7. Deploy to Cloud Run

A copy-paste version of this section, including key creation, local verification,
billing, IAM, and troubleshooting, is in [`docs/gemini-setup-and-deploy.md`](docs/gemini-setup-and-deploy.md).

The repository includes a `Dockerfile` and `.gcloudignore` for a one-command deploy. Enable the APIs once, store the keys in Secret Manager, then deploy:

```bash
gcloud config set project YOUR_PROJECT_ID
gcloud services enable \
  run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com secretmanager.googleapis.com

# Gemini API key from https://aistudio.google.com/apikey
printf '%s' 'YOUR_GEMINI_KEY' | \
  gcloud secrets create gemini-api-key --data-file=-

# Encrypts saved cases. Required when APP_ENV=production.
./venv/bin/python -c \
  "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())" | \
  gcloud secrets create app-encryption-key --data-file=-

gcloud run deploy nyayadost \
  --source . \
  --region asia-south1 \
  --allow-unauthenticated \
  --memory 1Gi --cpu 1 \
  --timeout 300 \
  --min-instances 0 --max-instances 1 \
  --set-secrets GEMINI_API_KEY=gemini-api-key:latest,APP_ENCRYPTION_KEY=app-encryption-key:latest \
  --set-env-vars APP_ENV=development,APP_HOST=0.0.0.0,DATABASE_URL=sqlite:////tmp/nyayadost.db,OBJECT_STORE=local,OBJECT_STORE_DIR=/tmp/objects,OTP_DEV_MODE=true
```

Then check the live mode:

```bash
curl -s "$(gcloud run services describe nyayadost \
  --region asia-south1 --format='value(status.url)')/api/health" | python -m json.tool
```

Notes for the demo deployment:

- **`APP_ENV=development` is demo-only.** It keeps the console OTP login usable without an SMS provider. A real deployment sets `APP_ENV=production`, fills the MSG91 values, and turns `OTP_DEV_MODE` off.
- **SQLite in `/tmp` is demo-only.** Saved cases disappear on a cold start. Use Cloud SQL (Postgres) for anything durable, and raise `--max-instances` only after moving off SQLite.
- **Redis is not provisioned.** Rate limits fall back to per-process memory, and OCR/audio/reminder worker jobs do not run. The public scan → explain → listen flow is unaffected.
- **Set a budget alert** in Cloud Billing before the event. Vision and TTS calls are cheap at demo volume but not free.

---

## Offline mode vs. Gemini live mode

The app chooses its mode at startup:

| Mode | When | What happens |
| --- | --- | --- |
| `offline-demo` | `GEMINI_API_KEY` is empty | The deterministic rulebook handles analysis. Translation uses a legal phrasebook, TTS returns a soft demo WAV, STT returns a labelled demo transcript, and photo upload returns a clear "add a key" message. |
| `live` | `GEMINI_API_KEY` is set | Gemini Vision reads photos, Gemini translates and answers, Gemini TTS speaks, and Gemini Transcribe handles dictation. If a live call fails, the response is marked `degraded` and a clearly labelled fallback is returned. |

The UI always shows the current mode and labels fallback output. Mock audio is never presented as real speech.

### Gemini environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` | empty | Enables live Gemini calls. Never commit a real key. |
| `GEMINI_MODEL` | `gemini-4-hydrogen` | Text + translation model. |
| `GEMINI_VISION_MODEL` | `gemini-4-hydrogen` | Reads photographed notices. |
| `GEMINI_TTS_MODEL` | `gemini-3.8-flash-tts` | Text-to-speech model. |
| `GEMINI_STT_MODEL` | `gemini-3.5-transcribe` | Speech-to-text model. |
| `GEMINI_LIVE_MODEL` | `gemini-4-live` | Reserved for the real-time voice stretch goal. |
| `GEMINI_FALLBACK_MODELS` | `gemini-3.6-flash,gemini-3.5-flash` | Tried in order when the text/vision model is busy. |
| `GEMINI_TTS_VOICE` | `Kore` | Default Gemini voice. |
| `GEMINI_TIMEOUT` | `30` | Per-request timeout in seconds. |

Get a key from https://aistudio.google.com/apikey. The SDK is `google-genai >= 3.7.0` and uses the Interactions API (`client.interactions.create`).

### App and limit variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `APP_ENV` | `development` | `production` enables production defaults and HSTS over HTTPS. |
| `APP_DEBUG` | `true` outside production | Enables Uvicorn reload when using `python main.py`. |
| `APP_HOST` | `127.0.0.1` | Bind host for `python main.py`. |
| `APP_PORT` | `8000` | Bind port for `python main.py`. |
| `TRUST_PROXY` | `false` | Read `X-Forwarded-For` for rate limiting when behind a trusted proxy. |
| `MAX_UPLOAD_MB` | `10` | PDF or photo upload limit. |
| `MAX_PDF_PAGES` | `60` | Maximum pages read from a PDF. |
| `MAX_TEXT_CHARS` | `50000` | Maximum pasted notice length. |
| `MAX_TTS_CHARS` | `900` | Maximum spoken text length. |
| `MAX_TRANSLATE_CHARS` | `5000` | Maximum translation length. |
| `MAX_STT_MB` | `10` | Audio upload limit. |
| `RATE_LIMIT_ANALYZE` | `30` | Analyses allowed per client per window. |
| `RATE_LIMIT_VOICE` | `25` | Voice/translation requests per client per window. |
| `RATE_LIMIT_WINDOW_SECONDS` | `60` | Rate-limit window length. |

---

## Demo flow

1. Open the home page. The header shows **Offline demo** unless Gemini is configured.
2. In **Explain a notice**, choose a language, then press **Load** on one of the nine sample notices.
3. Press **Explain this notice**. The staged status reads through parsing, distillation, and translation while the analysis runs.
4. Review the **Citizen Breakdown**:
   - 📌 What This Notice Means
   - ⏳ Critical Deadlines with days remaining and the source of each date
   - ✅ Immediate Next Steps with a persistent checklist
5. Switch to **Original Legalese**, **Glossary**, or **Reply Draft**.
6. Press **Load audio** for a spoken explanation. In offline mode, use **Use device voice** to hear the full text through the browser.
7. Change the language selector. The existing analysis is re-run in the new language.
8. Try **Upload PDF or photo** with a text-based PDF or a phone photo of a printed notice. The preview appears before analysis.
9. Open **NyayaGuide** to read a practical guide for the selected notice type.
10. Open **Legal Aid** and choose a state and district to find the demo DLSA entry and application steps.
11. To keep an explanation, press **Save to My cases**. If you are signed out, the app opens **My cases** and asks for a mobile number. In development, the six-digit code is shown on screen and in the server log.
12. Open **My cases** to see saved notices, mark deadlines done, download the original document, or create audio with the background worker.
13. Use **Download my data** for a JSON export, or **Delete account** to start the 30-day deletion grace period. Signing in again during the grace period cancels the deletion.

Useful sample inputs live in `server/data/samples.json`. The PDF fixture in `tests/fixtures/sample_notice.pdf` is a one-page text PDF suitable for upload testing.

---

## API overview

All API routes are under `/api`. Errors use a consistent JSON shape:

```json
{
  "ok": false,
  "error": {
    "code": "not_pdf",
    "message": "That file does not look like a PDF.",
    "hint": "Upload a PDF file, or paste the notice text in the text tab.",
    "request_id": "req_…",
    "details": null
  }
}
```

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Health, version, mode, locales, and IST time. |
| `GET` | `/api/bootstrap?language=mr` | Languages, notice types, samples, and client limits. |
| `POST` | `/api/analyze` | Analyze pasted text. |
| `POST` | `/api/analyze/upload` | Analyze a PDF or photo upload (`multipart/form-data`). Photos go through Gemini Vision, then the same rulebook. |
| `POST` | `/api/translate` | Gemini translation or offline phrasebook fallback. |
| `POST` | `/api/tts` | Gemini TTS speech or demo WAV fallback. |
| `POST` | `/api/stt` | Gemini Transcribe transcription or demo transcript fallback. |
| `GET` | `/api/guide/{notice_type}?language=ta` | NyayaGuide content for a notice type. |
| `GET` | `/api/legal-aid/options` | States, districts, helpline, and website. |
| `GET` | `/api/legal-aid?state=Maharashtra&district=Pune` | Matched or approximate DLSA entry. |
| `POST` | `/api/auth/request-otp` | Send a six-digit login code. |
| `POST` | `/api/auth/verify-otp` | Verify the code and set an HttpOnly session cookie. |
| `GET` | `/api/auth/me` | Current account, or `null`. |
| `POST` | `/api/auth/logout` | Revoke the current session. |
| `GET` | `/api/auth/account/export` | Download all saved data as JSON. |
| `DELETE` | `/api/auth/account` | Start the 30-day account deletion period. |
| `GET` | `/api/cases` | List the signed-in user's saved cases. |
| `POST` | `/api/cases/text` | Analyze and save pasted notice text. |
| `POST` | `/api/cases/upload` | Analyze and save a PDF (`multipart/form-data`). |
| `GET` | `/api/cases/{id}` | Case detail with analysis, documents, and deadlines. |
| `PATCH` | `/api/cases/{id}` | Change the title or status. |
| `DELETE` | `/api/cases/{id}` | Start the deletion grace period for a case. |
| `GET` | `/api/cases/{id}/documents/{document_id}/download` | Download the original document. |
| `PATCH` | `/api/deadlines/{id}` | Mark a deadline pending, done, or dismissed. |
| `POST` | `/api/jobs/tts` | Queue audio in the background. |
| `GET` | `/api/jobs/{id}` | Background job status. |
| `GET` | `/api/jobs/{id}/audio` | Download encrypted-at-rest audio once ready. |

The public analysis routes (`/api/analyze`, `/api/analyze/upload`) stay stateless and never save a document. Saving is a separate, explicit signed-in action through `/api/cases/*`.

Notice type IDs:

`cheque_bounce`, `rent_eviction`, `loan_recovery`, `consumer`, `maintenance`, `property`, `employment`, `tax`, `generic`.

Language codes:

`en`, `hi`, `mr`, `gu`, `ta`, `te`, `bn`.

### Example: analyze pasted text

```bash
curl -sS http://127.0.0.1:8000/api/analyze \
  -H 'Content-Type: application/json' \
  -d '{
    "text": "LEGAL NOTICE UNDER SECTION 138 OF THE NEGOTIABLE INSTRUMENTS ACT, 1881. You issued a cheque for Rs. 1,85,000 which was returned unpaid. Pay within 15 days of receipt of this notice, failing which criminal proceedings will be initiated.",
    "language": "mr",
    "source_name": "Pasted notice"
  }'
```

### Example: analyze a PDF

```bash
curl -sS http://127.0.0.1:8000/api/analyze/upload \
  -F 'file=@tests/fixtures/sample_notice.pdf;type=application/pdf' \
  -F 'language=en'
```

### Example: sign in and save a case

In development the response includes `dev_code`. In production the code is sent by SMS.

```bash
# 1. Request a code
curl -sS http://127.0.0.1:8000/api/auth/request-otp \
  -H 'Content-Type: application/json' \
  -d '{"phone":"9876543210"}'

# 2. Verify it and keep the session cookie
curl -sS -c cookies.txt http://127.0.0.1:8000/api/auth/verify-otp \
  -H 'Content-Type: application/json' \
  -d '{"phone":"9876543210","code":"123456"}'

# 3. Save a notice
curl -sS -b cookies.txt http://127.0.0.1:8000/api/cases/text \
  -H 'Content-Type: application/json' \
  -d '{"text":"LEGAL NOTICE UNDER SECTION 138 ... Pay within 15 days ...","language":"en"}'

# 4. List saved cases
curl -sS -b cookies.txt http://127.0.0.1:8000/api/cases
```

### Example: find a DLSA

```bash
curl -sS 'http://127.0.0.1:8000/api/legal-aid?state=Maharashtra&district=Pune'
```

---

## Project structure

```text
.
├── main.py                     # python main.py launcher + uvicorn main:app entry point
├── requirements.txt
├── Dockerfile                  # Cloud Run image
├── .env.example
├── AGENTS.md                   # rules for AI coding agents
├── docs/
│   └── hackathon-submission.md # theme, Gemini mapping, demo script, checklist
├── server/
│   ├── main.py                 # FastAPI app, middleware, static files, error pages
│   ├── config.py               # environment-driven settings
│   ├── security.py             # Fernet encryption, phone/OTP/session helpers
│   ├── db.py                   # SQLAlchemy engine, Base, sessions, init
│   ├── db_models.py            # users, cases, documents, deadlines, jobs, audit
│   ├── jobs.py                 # arq queue helpers
│   ├── worker.py               # OCR, audio, reminder, and purge worker
│   ├── errors.py               # typed citizen-safe errors
│   ├── models.py               # Pydantic request/response contracts
│   ├── routers/
│   │   ├── api.py              # public analysis, guide, legal-aid routes
│   │   ├── auth.py             # OTP login and account lifecycle
│   │   ├── cases.py            # saved cases, documents, deadlines
│   │   ├── jobs.py             # background job status and audio
│   │   └── deps.py             # signed-in user dependencies
│   ├── services/
│   │   ├── simplifier.py       # detection, extraction, deadlines, localized response
│   │   ├── document_parser.py  # defensive in-memory PDF parsing
│   │   ├── ocr.py              # pdfium + Tesseract OCR
│   │   ├── gemini_service.py   # Gemini vision, translation, TTS, STT + offline fallbacks
│   │   ├── localization.py     # locale loading and normalization
│   │   ├── content.py          # samples, NyayaGuide, legal-aid directory
│   │   ├── audio.py            # generated demo WAV
│   │   ├── auth.py             # OTP, sessions, export, account deletion
│   │   ├── cases.py            # saving, encrypting, and deleting cases
│   │   ├── audit.py            # append-only audit helper
│   │   ├── reminders.py        # due-deadline SMS reminders
│   │   ├── purge.py            # grace-period purge and audit de-identification
│   │   ├── object_store.py     # encrypted local / S3 object storage
│   │   ├── sms.py              # console / MSG91 SMS delivery
│   │   └── ratelimit.py        # Redis sliding-window limiter with memory fallback
│   └── data/
│       ├── locales/            # en, hi, mr, gu, ta, te, bn
│       ├── samples.json
│       ├── guides.json
│       └── legal_aid.json
├── templates/
│   ├── index.html
│   └── error.html
├── static/
│   ├── css/styles.css
│   ├── js/app.js
│   ├── js/theme-init.js
│   └── favicon.svg
├── scripts/
│   └── smoke_test.py
└── tests/
    ├── test_core.py
    └── fixtures/
        ├── sample_notice.pdf
        └── sample_notice.txt
```

### How the analysis works

1. **Normalize and parse.** Pasted text is trimmed. PDFs are read in memory, checked for size/type/pages, extracted with `pypdf`, and normalized so wrapped words and numbers are reconstructed.
2. **Detect the notice type.** A weighted rulebook scores legal phrases, statutes, and remedies across nine categories.
3. **Extract facts.** Dates, notice date, amount (including Indian grouping and PDF line wraps), sender, and response deadline are pulled out with guarded regular expressions.
4. **Build the citizen answer.** The selected locale supplies the summary frame, deadline labels, checklist steps, glossary, and reply draft. Deadlines are calculated in IST and include the source of the date.
5. **Render safely.** The frontend inserts every API/user string with `textContent`, never `innerHTML`.

The rulebook is deliberately deterministic: it works without an API key, produces repeatable demo results, and does not send the notice to an LLM.

### How saving and background work fit in

1. **Sign in.** A six-digit code creates or finds the account by phone hash, then sets an HttpOnly cookie.
2. **Save.** The analysis is serialized and encrypted, each deadline becomes a row, and the original is encrypted into the object store (or kept as encrypted text for pasted notices).
3. **Scanned PDFs.** An image-only PDF is stored and queued. The worker renders pages with `pypdfium2`, runs Tesseract, writes the extracted text back, re-runs the rulebook, and replaces the placeholder analysis.
4. **Audio.** The background TTS job calls Gemini TTS (or the labelled demo tone), encrypts the audio, stores it, and serves it only to the owner after the job completes.
5. **Reminders.** A 15-minute cron job checks pending deadlines at 7, 3, 1, and 0 days. The unique constraint on `(deadline_id, offset_days, channel)` prevents duplicate sends.
6. **Deletion.** A daily cron job hard-deletes rows and objects past their grace period, then de-identifies audit rows older than the retention window.

---

## Privacy and safety

- **Saved only with consent.** Public analysis is stateless. A PDF or pasted notice is stored only when a signed-in user presses **Save to My cases**.
- **Encrypted at rest.** Phone numbers, case titles, full analyses, extracted text, and stored documents are encrypted with Fernet. Postgres stores ciphertext; the object store receives only encrypted bytes. The key is in `.env` or a secret manager, never in the repository.
- **No plaintext lookup values.** Phone numbers are found by an HMAC-SHA256 keyed hash, not by the number itself. OTPs and session tokens are also stored only as hashes.
- **Short-lived sessions.** Login uses an opaque HttpOnly, `SameSite=Lax` cookie. The raw token is never stored server-side. Sessions expire after 30 days and can be revoked.
- **Deletion and retention.** Deleting a case or account hides it immediately and starts a 30-day grace period. A daily worker removes database rows and encrypted objects after the grace period, then de-identifies old audit rows. Users can export a JSON copy at any time.
- **Audit without content.** Audit rows record actions, hashed IP addresses, and safe metadata, never notice text or phone numbers.
- **Background work.** OCR, audio, and reminders run in a separate `arq` worker. Reminders are skipped for deleted accounts and cases.
- **Gemini is explicit.** The local server does not call Gemini for analysis. Photo reading, translation, speech, and transcription are separate actions. When configured, only the photo, text, or audio needed for that action is sent.
- API responses are `Cache-Control: no-store`.
- The app never renders user text with `innerHTML`.
- Rate limits use Redis when available; development falls back to per-process memory. A production deployment should always run Redis.
- The demo legal-aid directory is indicative. Always call **15100** or the local DLSA to confirm the address, phone number, and hours.

---

## Error handling

The backend distinguishes expected, citizen-safe errors (`AppError`, `DocumentError`, `RateLimitError`) from unexpected failures. Expected errors keep their friendly message and hint. Unexpected failures are logged with a request ID and returned as a generic 500 message without internal details.

The frontend wraps every request in one `api()` helper with a timeout and a single error shape. Network failures, timeouts, 4xx responses, and malformed JSON all become an on-screen alert and toast. When a new analysis fails, the previous result is kept visible.

PDF-specific failures are explained directly:

- empty file
- not a PDF
- too large
- password-protected
- damaged/unreadable
- no pages
- scanned image with no selectable text
- pages that could not be extracted

Scanned PDFs tell the citizen to copy the text or use a phone text scanner instead.

---

## Limitations and next steps

- The analysis engine is a curated rulebook for nine notice families, not a general legal AI. Unfamiliar notices get a generic explanation and a warning.
- The legal-aid directory is a demo dataset, not a live government feed.
- NyayaGuide articles are English-first with a localized native summary. Full article translation would be the next content milestone.
- Live Gemini behavior depends on API access, quotas, and model availability. Offline fallbacks keep the demo usable.
- Tables are created with `Base.metadata.create_all()` today. Add Alembic migrations before the first production schema change.
- OTP delivery defaults to the console. A real deployment must configure MSG91 (or another provider), disable `OTP_DEV_MODE`, and run behind HTTPS so the session cookie is `Secure`.
- The local object store is suitable for one machine. Use the S3 adapter for a multi-instance deployment.
- For production, also add backup/restore drills, a shared Redis instance, structured request logging/telemetry, and a reviewed legal-content workflow.

---

## License and attribution

Built for **Build with Gemini: Pune Metro Edition** (GDG Pune, 5 December 2026), in the **Civic/Community** theme. The legal explanations are educational demo content. Google Gemini provides vision, translation, text-to-speech, and transcription when configured. Fonts are loaded from Google Fonts with local serif/sans fallbacks when the network is unavailable.
