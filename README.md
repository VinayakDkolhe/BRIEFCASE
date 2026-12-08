# BRIEFCASE (NyayaDost)

**Legal and civic notices explained in plain, everyday language.**

BRIEFCASE is a citizen-focused web application built for **Build with Gemini: Pune Metro Edition (GDG Pune)** under the **Civic/Community** theme. It takes an Indian legal or civic notice and turns confusing legal text into a clear action plan: what the notice means, whether it shows signs of a scam, which deadlines matter, what documents to prepare, a draft reply, and where to get free government legal help.

> **Disclaimer:** BRIEFCASE explains documents in simple language for awareness and education. It is not a law firm and does not replace legal advice. Confirm important steps with a licensed advocate or your District Legal Services Authority (DLSA). The free national NALSA legal-aid helpline is **15100**.

---

## 1. Website Overview (Point-Wise Guide)

- **Built for clarity and accessibility:** Designed for senior citizens, tenants, gig workers, shopkeepers, and everyday citizens across Pune and India.
- **No login required for public help:** Anyone can paste, upload, photograph, or speak a notice and get a full explanation immediately without creating an account.
- **Seven Indian languages supported site-wide:** Switch the website at any time between **English (`en`)**, **Marathi (`mr`)**, **Hindi (`hi`)**, **Gujarati (`gu`)**, **Tamil (`ta`)**, **Telugu (`te`)**, and **Bengali (`bn`)**. Switching languages updates navigation, headings, buttons, explanations, scam checks, checklists, legal guides, legal-aid details, and audio.
- **Honest online and offline modes:**
  - **Offline demo mode (no API key needed):** The deterministic Python legal rulebook runs analysis locally without calling external LLMs. Localized data files, phrasebooks, demo audio WAVs, and demo transcripts keep every feature usable.
  - **Live Gemini mode (when `GEMINI_API_KEY` is configured):** Adds Google Gemini vision reading, live translation, natural TTS voices, audio transcription, interactive Q&A, customized reply drafting, personalized guides, and Live API sessions. Failed external calls automatically fall back and label outputs clearly.
- **UI design and experience:**
  - Plays a theme-matched briefcase opening animation on first visit.
  - Displays a compact animated briefcase loader during active user requests (such as analyzing a document, loading guides, or looking up legal aid).
  - Uses a warm translucent frosted-glass button style across light mode (parchment cream) and dark mode (warm cocoa-umber).
  - Includes a one-tap **Text A+** button for larger, easier-to-read fonts and a **Dark / Light** theme switcher saved in browser storage.
  - Works on both desktop and mobile screens with a responsive hamburger drawer menu and installable Progressive Web App (PWA) manifest (`static/manifest.json` and `static/sw.js`).

---

## 2. Main Navigation and Page Sections

The top bar provides four core views plus site controls:

- **EXPLAIN NOTICE (`/`):** The main step-by-step notice reading room and breakdown workspace.
- **LEGAL GUIDES (`/guide`):** Practical legal playbooks covering 12 common Indian legal and civic notice categories.
- **FREE LEGAL AID (`/legal-aid`):** District Legal Services Authority (DLSA) finder across all 36 States and Union Territories, including nearest-office GPS lookup and free helpline access.
- **MY CASES (`/cases`):** Optional private case vault secured with phone number OTP login, encryption at rest, deadline tracking, and document export.
- **Top bar utility controls:**
  - Website language selector (desktop header dropdown and quick pills).
  - **Text A+** toggle for larger text.
  - **Offline demo / Live** status pill showing the active engine mode.
  - **Sign in / Account** button for OTP login.
  - **Light / Dark** theme toggle switch.

---

## 3. Section 1: Explain Notice Workspace (Reading Room)

### Quick-Start Options
- **One-click sample notices:** Try real-world examples without uploading a file using quick scenario chips (`Cheque Bounce (Rs. 1.85L)`, `Shop Rent & Eviction`, `Loan Recovery`, and `Consumer Dispute`).
- **Downloadable sample files:** Four ready-to-download samples (`cheque-bounce-notice.png`, `rent-eviction-notice.png`, `cheque-bounce-notice.pdf`, and `rent-eviction-notice.pdf`) sit below the input panel for testing file uploads.
- **Easy 3-Step Mode:** Optional guided mode that walks users sequentially through **1. Language**, **2. Notice**, and **3. Answer** using **Back** and **Next Step** buttons.

### Four Ways to Input a Notice
- **Paste text:** Paste notice text directly into the text box, view a live character count, or clear the box in one click.
- **Upload photo / PDF:**
  - Drag and drop or select **1 PDF** (previewed inside the browser with **Fit width**, **100%**, and **Open in new tab** controls) or **1 to 5 notice photos** (automatically stitched together for multi-page notices).
  - Supports JPEG, PNG, WEBP, HEIC/HEIF, and PDF up to 10 MB by default.
  - Includes an **Inspect OCR Boxes** overlay button to visualize detected text blocks when Google Cloud Vision / Gemini Vision is enabled.
- **Use camera:** Start your device camera right inside the browser, frame a printed letter, and tap **Capture & preview**. Camera video stays local until you capture and analyze.
- **Speak notice:**
  - Record speech directly via microphone with a live timer, audio playback preview, discard button, and **Use this transcript** control.
  - Or upload an existing audio clip to transcribe with Gemini Transcribe (or labelled demo transcript offline).

### What the Citizen Breakdown Shows
Once you click **EXPLAIN THIS NOTICE >>**, a three-stage progress indicator runs and opens your answer across six dedicated result tabs and safety cards:

- **12 Supported Notice Categories:**
  - `cheque_bounce` (Section 138 Negotiable Instruments Act)
  - `rent_eviction` (Landlord / tenant / shop eviction)
  - `loan_recovery` (Bank / NBFC / EMI recovery & SARFAESI)
  - `consumer` (Consumer disputes / defective goods or services)
  - `maintenance` (Housing society / building maintenance dues)
  - `property` (Property, title, easement, or trespass notices)
  - `employment` (Salary, termination, bond, or workplace notices)
  - `tax` (Income tax / GST demands and intimations)
  - `traffic_challan` (Traffic e-challans / Lok Adalat notices)
  - `municipal_civic` (Municipal corporation / property tax / encroachment / civic notices)
  - `cyber_dispute` (Cybercrime / bank freeze / UPI hold / IT Act notices)
  - `generic` (General fallback explanation for any other legal paper)

- **Authenticity & Scam Check Card:**
  - Scans notices for high-risk fraud patterns such as "digital arrest" or video interrogation threats, demands to pay via personal UPI / QR codes / wallets, extreme 1-to-2-hour arrest panic threats, fake CBI / Customs / FedEx narcotics parcel claims, and fake online warrant-closing fees.
  - Highlights genuine statutory indicators (such as advocate details, postal dispatch wording, and standard Indian statutory sections) and provides step-by-step verification advice in all 7 languages.

- **Master Audio Explanation Player:**
  - Generates spoken audio in your chosen language using Gemini TTS with selectable voices (`Kore`, `Aoede`, `Puck`, `Charon`), or falls back to a labelled offline WAV plus browser device speech (`Use phone/computer voice`).
  - Displays an interactive audio waveform with play/pause, scrubbing, and `0.75x`, `1x`, and `1.25x` playback speeds.

- **Result Tab 1 — Summary & Dates:**
  - Plain-language **What This Notice Means** summary card with copy, full-screen expansion, **Save to My Cases**, and **Share 24h Caregiver Brief** (generates an expiring read-only link under `/share/{token}` for trusted family members).
  - **Key facts strip** displaying extracted sender, notice date, claim amount, and detected legal section/basis.
  - **Critical Deadlines** in India Standard Time (IST) showing exact remaining days, urgency level, date source, and one-tap `.ics` calendar download (`/api/calendar/ics`) to add reminders to Google Calendar or phone calendars.
  - **Smart Personal Deadline Reminder** panel to set personal alert intervals (`7 days`, `3 days`, `1 day`, and due date) and test alerts in the browser.
  - **Important Point Highlighter** displaying the notice text with color-coded phrase filters (`All Important Points`, `Money & Demands`, `Dates & Deadlines`, `Legal Sections`, `Risks & Warnings`).
  - **Personalised Action Plan** tailored to your profile (`Senior Citizen`, `Tenant / Renter`, `Small Shopkeeper`, `Gig / Platform Worker`, `Salaried / General`) and optional personal context (e.g., partial payment made), producing a calm first step, ordered plan, mistakes to avoid, and documents to keep ready.
  - **Immediate Next Steps checklist** with persistent completion tracking, visual progress bar, **Print**, and **Share**.

- **Result Tab 2 — Written Explanation:**
  - Distraction-free readable summary view with collapsible accordion toggle and a **Cover Whole Screen** mode (`Esc` to exit).

- **Result Tab 3 — Ask Assistant:**
  - Threaded Q&A panel grounded in the current notice, featuring one-tap starter questions (`What happens if I miss the deadline?`, `Which documents should I collect?`, `Can I request extra time?`), custom text questions, spoken-answer toggle, and a **Start Live Session** button for Gemini Live API audio/text sessions.

- **Result Tab 4 — Reply Draft:**
  - Pre-filled reply letter draft specific to the detected notice category.
  - Built-in **Tailor draft with your details** form (your name, sender name, factual details) that customizes the draft via Gemini (or safe local template offline), with **Copy draft** and **Print draft** buttons.

- **Result Tab 5 — Original & Translate:**
  - Displays the full original extracted/pasted notice text side by side with an on-demand **Translate the original** panel that converts the complete raw text into your chosen language.

- **Result Tab 6 — Word Meanings:**
  - Glossary decoding formal legal terminology found in the notice into simple everyday definitions.

---

## 4. Section 2: Voice Helper Chatbot

Available both as an embedded high-contrast section on the main page and as a floating **Voice Helper** drawer accessible from anywhere on the site:

- **Voice input button (`TAP & SPEAK YOUR QUESTION`):** Records your spoken question and answers in your currently selected website language.
- **Auto-speak toggle (`Always read answers aloud`):** Reads answers back automatically when enabled.
- **One-tap quick intent chips:** Instant buttons to **Explain my notice simply**, **What is my last date?**, **Take me to Free Legal Aid**, **Help me upload a photo**, or **Call free helpline 15100**.
- **Typed question bar:** Type any simple question and submit with **ASK >>** if you prefer typing over speaking.
- **Direct government aid shortcuts:** Quick links beside the chat to dial **15100** (free NALSA helpline) and open **Pune DLSA Map** directly in Google Maps.

---

## 5. Section 3: Legal Guides (`/guide`)

- Covers all **12 notice categories** in all **7 languages**.
- Selecting a notice type and clicking **Open guide >>** displays:
  - Plain-language overview and a localized summary in your chosen language.
  - Ordered checklist (**What to do, in order**).
  - Required paperwork (**Documents to collect**).
  - Escalation stages (**Timeline**).
  - Pitfalls to avoid (**Common mistakes**).
  - Warning triggers (**When to call a lawyer**).
  - Key arguments to include (**Points for your reply**) and safety disclaimer.

---

## 6. Section 4: Free Legal Aid Finder (`/legal-aid`)

- **36 States & Union Territories directory:** Select a state and district, or type a district manually if it is not listed.
- **One-tap shortcuts:**
  - **Use My Location:** Finds the nearest DLSA center by GPS coordinates across 12 mapped DLSA locations (`/api/legal-aid/nearest`).
  - **Quick fill: Pune:** Instantly pre-fills Maharashtra / Pune for local testing and demonstrations.
- **Actionable output card:**
  - Shows office name, address, phone number, localized working hours, Google Maps directions link, direct **15100** dial button, and NALSA website link (`nalsa.gov.in`).
  - Lists eligibility criteria under NALSA rules, documents to carry, and step-by-step application instructions in all 7 languages.

---

## 7. Section 5: My Cases, Accounts & Privacy (`/cases`)

- **Private by default:** Public `/api/analyze` and `/api/analyze/upload` requests run in memory and discard data immediately after responding.
- **Phone + OTP authentication:**
  - Enter a 10-digit Indian mobile number to receive a 6-digit one-time code (`/api/auth/request-otp`).
  - In development (`OTP_DEV_MODE=true`, `SMS_PROVIDER=console`), the code is shown on screen and in logs; in production (`SMS_PROVIDER=msg91`), codes are delivered via SMS.
  - Verifying creates an HttpOnly, `SameSite=Lax` session cookie storing only a token hash on the server.
- **Encryption at rest:**
  - Phone numbers, case titles, analyses, extracted notice text, uploaded documents, and generated audio are encrypted with **Fernet** (`APP_ENCRYPTION_KEY`) before hitting Postgres or object storage (`data/objects/` locally or S3/MinIO/R2).
  - Phone numbers are indexed using an HMAC-SHA256 keyed lookup hash rather than plaintext.
- **Case & deadline management:**
  - View saved cases, inspect deadlines, mark deadlines as pending/done/dismissed, download original encrypted documents, and trigger background audio generation.
  - **Download my data** exports your account data as JSON; **Delete account** or **Delete case** hides records immediately, starts a 30-day grace period (cancelled if you sign in again before expiry), and purges records cleanly afterward.
- **Optional background workers (`arq` + Redis):**
  - Handles Tesseract OCR (`pypdfium2` + `tesseract`) for image-only scanned PDFs, asynchronous TTS generation, deadline SMS reminders (`7`, `3`, `1`, and `0` days before due date), and scheduled purge/de-identification of old audit rows.
  - If Postgres or Redis is not running, the public explainer, guides, legal aid, scam check, and caregiver sharing continue working seamlessly using in-memory fallback rate limits.

---

## 8. Quick Start (Local Setup)

### Prerequisites
- Python 3.11+ (tested with Python 3.13 in `venv`)
- Optional for saved accounts/workers: PostgreSQL 17, Redis, Tesseract OCR, and Poppler

### Step-by-Step Setup

1. **Create and activate a virtual environment**
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   ```
   On Windows PowerShell:
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   ```

2. **Install dependencies**
   ```bash
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```

3. **Create local configuration**
   ```bash
   cp .env.example .env
   ```
   - Leave `GEMINI_API_KEY` empty to run immediately in **offline demo mode**.
   - To enable live Gemini features, get a key from Google AI Studio (`https://aistudio.google.com/apikey`) and add it to `.env` (or run `./venv/bin/python scripts/set_gemini_key.py`). Never commit `.env` or `.dev_secret`.

4. **Start the web server**
   ```bash
   ./venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000
   ```
   - Or run `python main.py` for development reload mode.
   - Open `http://127.0.0.1:8000/` in your browser.
   - Interactive API docs are at `http://127.0.0.1:8000/api/docs`.

5. **Optional: Enable Saved Cases & Background Workers**
   - Install and start Postgres and Redis (example on macOS with Homebrew):
     ```bash
     brew install postgresql@17 redis tesseract poppler
     brew services start postgresql@17
     brew services start redis
     createuser --encrypted --pwprompt nyayadost
     createdb --owner=nyayadost nyayadost
     ```
   - Set a persistent `APP_ENCRYPTION_KEY` in `.env` for non-ephemeral environments:
     ```bash
     ./venv/bin/python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
     ```
   - Run the API server in terminal 1 and the `arq` worker in terminal 2:
     ```bash
     ./venv/bin/python -m uvicorn server.main:app --host 127.0.0.1 --port 8000 --reload
     ./venv/bin/arq server.worker.WorkerSettings
     ```

---

## 9. Configuration Reference

### Gemini & Vision Environment Variables
- `GEMINI_API_KEY`: Enables live Gemini calls (default: empty -> `offline-demo` mode).
- `GEMINI_MODEL`: Primary text/analysis assistant model (default: `gemini-4-hydrogen`).
- `GEMINI_VISION_MODEL`: Vision model for uploaded/captured photos (default: `gemini-4-hydrogen`).
- `GEMINI_TTS_MODEL`: Speech generation model (default: `gemini-3.8-flash-tts`).
- `GEMINI_STT_MODEL`: Speech transcription model (default: `gemini-3.5-transcribe`).
- `GEMINI_LIVE_MODEL`: Live multimodal conversation model (default: `gemini-4-live`).
- `GEMINI_FALLBACK_MODELS`: Comma-separated fallback list tried on `503`/timeout (default: `gemini-3.6-flash,gemini-3.5-flash`).
- `GEMINI_TTS_VOICE`: Default speaker voice (`Kore`).
- `GEMINI_TIMEOUT`: Per-call timeout in seconds (code default `8.0`; `.env.example` sets `30`).
- `GOOGLE_CLOUD_VISION_API_KEY`: Optional Cloud Vision API key for bounding-box OCR overlay inspection.

### Application, Upload & Rate-Limit Variables
- `APP_ENV`: `development` or `production` (default: `development`; enables `Secure` cookies/HSTS in production).
- `APP_HOST` / `APP_PORT`: Server bind host and port (defaults: `127.0.0.1`, `8000`).
- `APP_TIMEZONE`: Timezone for deadline countdowns (default: `Asia/Kolkata`).
- `MAX_UPLOAD_MB` / `MAX_PDF_PAGES`: Document limits (defaults: `10` MB, `60` pages).
- `MAX_TEXT_CHARS` / `MAX_TRANSLATE_CHARS` / `MAX_TTS_CHARS`: Text length caps (defaults: `50000`, `5000`, `900`).
- `RATE_LIMIT_ANALYZE` / `RATE_LIMIT_VOICE` / `RATE_LIMIT_WINDOW_SECONDS`: Sliding-window limits (defaults: `30`, `25` per `60` seconds).
- `DATABASE_URL` / `REDIS_URL`: Persistence and queue URLs.
- `OBJECT_STORE`: `local` (`data/objects/`) or `s3` (AWS S3 / MinIO / Cloudflare R2).
- `SMS_PROVIDER` / `OTP_DEV_MODE`: `console` + `true` for local dev, `msg91` + `false` for production SMS.

---

## 10. API Endpoints Reference

All API responses return structured JSON; errors include `ok: false` and `{ code, message, hint, request_id, details }`.

### Public Explainer, Guides, Legal Aid & Interactive Routes
- `GET /api/health` — Server version, mode (`live` or `offline-demo`), active locales, and IST time.
- `GET /api/bootstrap?language=mr` — Languages, notice types, samples, and upload limits.
- `POST /api/analyze` — Stateless deterministic analysis of pasted notice text.
- `POST /api/analyze/upload` — Stateless analysis of a PDF or notice photo upload.
- `POST /api/analyze/multi-upload` — Multi-photo upload (up to 5 pages) stitched into a single analysis.
- `POST /api/scam-check` — Fraud red-flag and authenticity signal detector.
- `POST /api/translate` — Gemini translation or offline legal phrasebook fallback.
- `POST /api/tts` — Gemini TTS audio or labelled offline WAV tone fallback.
- `POST /api/stt` — Gemini Transcribe speech-to-text or demo transcript fallback.
- `POST /api/ask` — Notice-grounded Q&A assistant.
- `POST /api/reply/customize` — Tailors a reply draft with citizen facts and names.
- `POST /api/guide/personalized` — Builds a profile-specific action plan (`senior_citizen`, `tenant`, `shopkeeper`, `gig_worker`, `salaried`).
- `POST /api/vision/inspect` — Extracts bounding-box layout blocks for notice image inspection.
- `POST /api/live/token` & `WS /api/live/ws` — Ephemeral token setup and WebSocket relay for Gemini Live sessions.
- `GET /api/guide/{notice_type}?language=ta` — Legal guide for a notice type.
- `GET /api/legal-aid/options` — Complete list of 36 states/UTs and districts.
- `GET /api/legal-aid?state=...&district=...` — Matched or fallback DLSA center info and localized steps.
- `GET /api/legal-aid/nearest?lat=...&lon=...` — Nearest coordinate-mapped DLSA center.
- `POST /api/share/summary` & `GET /share/{token}` — Creates and views a 24-hour read-only Family Caregiver summary brief.
- `GET /api/calendar/ics` — Generates a downloadable `.ics` calendar deadline reminder.
- `GET /api/demo/telemetry` — Runtime mode and capability telemetry.

### Account, Saved Cases & Background Jobs Routes
- `POST /api/auth/request-otp` / `POST /api/auth/verify-otp` — Request and verify 6-digit phone OTP.
- `GET /api/auth/me` / `POST /api/auth/logout` — Current user session lookup and sign-out.
- `GET /api/auth/account/export` / `DELETE /api/auth/account` — Export saved user data as JSON or initiate 30-day account deletion.
- `GET /api/cases` / `POST /api/cases/text` / `POST /api/cases/upload` — List saved cases or save text/file analysis.
- `GET /api/cases/{id}` / `PATCH /api/cases/{id}` / `DELETE /api/cases/{id}` — Inspect, rename/update, or delete a saved case.
- `GET /api/cases/{id}/documents/{document_id}/download` / `DELETE /api/cases/{id}/documents/{document_id}` — Download or remove stored case documents.
- `PATCH /api/deadlines/{id}` — Update deadline status (`pending`, `done`, `dismissed`).
- `POST /api/jobs/tts` / `GET /api/jobs` / `GET /api/jobs/{id}` / `GET /api/jobs/{id}/audio` — Enqueue, poll, and download background encrypted TTS audio.

---

## 11. Project Structure

- `main.py` — Entry launcher for `python main.py` and Uvicorn `main:app`.
- `Dockerfile`, `.dockerignore`, `.gcloudignore` — Container build and Cloud Run deployment config.
- `.env.example` — Template for local environment variables.
- `server/`
  - `main.py` — FastAPI application, security headers middleware, SPA page routes, shared brief page `/share/{token}`, and citizen-friendly error handlers.
  - `config.py` — Environment settings loader.
  - `models.py` & `errors.py` — Pydantic API contracts and structured error types.
  - `db.py`, `db_models.py`, `security.py`, `jobs.py`, `worker.py` — SQLAlchemy models, Fernet encryption, OTP/session hashing, and `arq` background worker tasks.
  - `routers/` — `api.py`, `auth.py`, `cases.py`, `jobs.py`, `deps.py`.
  - `services/` — `simplifier.py` (deterministic legal analyzer), `document_parser.py` (in-memory PDF parser), `ocr.py`, `gemini_service.py`, `vision_service.py`, `scam_check.py`, `share_store.py`, `content.py`, `localization.py`, `audio.py`, `auth.py`, `cases.py`, `audit.py`, `reminders.py`, `purge.py`, `object_store.py`, `sms.py`, `ratelimit.py`.
  - `data/` — `locales/` (`en`, `hi`, `mr`, `gu`, `ta`, `te`, `bn`), `samples.json`, `guides.json`, `legal_aid.json`, `i18n_backend.json`.
- `templates/` — `index.html` and `error.html`.
- `static/` — `css/styles.css`, `js/app.js`, `js/i18n.js`, `js/page-init.js`, `js/theme-init.js`, `favicon.svg`, `manifest.json`, `sw.js`, and `samples/`.
- `scripts/` — `smoke_test.py`, `make_sample_notices.py`, `set_gemini_key.py`.
- `tests/` — `test_core.py`, `test_accounts.py`, and `fixtures/`.
- `docs/` — `gemini-setup-and-deploy.md` and `hackathon-submission.md`.

---

## 12. Testing and Deployment

### Run Automated Checks
- **Unit test suite:**
  ```bash
  ./venv/bin/python -m unittest discover -s tests -v
  ```
- **End-to-end API smoke suite (starts an ephemeral server automatically):**
  ```bash
  ./venv/bin/python scripts/smoke_test.py
  ```
- **Test against a running local server:**
  ```bash
  ./venv/bin/python scripts/smoke_test.py --base-url http://127.0.0.1:8000
  ```

### Deploy to Google Cloud Run
- Full setup, Secret Manager commands, billing prerequisites, and troubleshooting steps are documented in [`docs/gemini-setup-and-deploy.md`](docs/gemini-setup-and-deploy.md).
- Basic one-command deployment flow:
  1. Enable `run.googleapis.com`, `cloudbuild.googleapis.com`, `artifactregistry.googleapis.com`, and `secretmanager.googleapis.com`.
  2. Store `gemini-api-key` and `app-encryption-key` in Google Secret Manager.
  3. Deploy via `gcloud run deploy --source . --region asia-south1 --allow-unauthenticated ...` using the repository `Dockerfile`.
