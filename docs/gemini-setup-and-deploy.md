# Gemini setup, local test, and Cloud Run deploy

This is the hands-on version of the last three steps. Run everything from the
repository root:

```bash
cd /Users/vinayak/sarvam-hackathon
```

You need three things before the event:

1. A Gemini API key.
2. A Google Cloud project with billing enabled.
3. `gcloud` signed in to that project.

Docker is **not** required. `gcloud run deploy --source .` builds in Cloud Build.

---

## Step 1 — Get a Gemini API key and put it in `.env`

### 1.1 Create the key

1. Open <https://aistudio.google.com/apikey>.
2. Sign in with the Google account you will use for the hackathon.
3. Click **Create API key**.
4. Choose **Create API key in new project** (or an existing project you own).
   Remember the project ID it shows — you will use it for Cloud Run.
5. Copy the key. Treat it like a password. Do not paste it into chat, a commit,
   or a screenshot.

### 1.2 Put it in the local `.env`

The repository already has a `.env` with `GEMINI_API_KEY=` empty.

```bash
nano .env
```

Find this line:

```dotenv
GEMINI_API_KEY=
```

Replace it with:

```dotenv
GEMINI_API_KEY=YOUR_KEY_HERE
```

Save with `Ctrl+O`, `Enter`, then `Ctrl+X`.

Verify the key is present without printing it:

```bash
grep -q '^GEMINI_API_KEY=.\+' .env && echo "GEMINI_API_KEY is set" || echo "GEMINI_API_KEY is still empty"
```

Make sure `.env` is ignored by git:

```bash
git check-ignore .env && echo "safe: .env is gitignored"
```

If that command prints nothing, stop and tell me — the key must never be
committed.

### 1.3 Install the current SDK

```bash
./venv/bin/python -m pip install -r requirements.txt
./venv/bin/python -c "from google import genai; print('google-genai ready')"
```

### 1.4 One preflight call before starting the app

This catches a bad key, a disabled API, or a wrong model name before you spend
time debugging the UI.

```bash
./venv/bin/python - <<'PY'
from google import genai
from server.config import get_settings

settings = get_settings()
assert settings.gemini_api_key, "GEMINI_API_KEY is empty in .env"

client = genai.Client(
    api_key=settings.gemini_api_key,
    http_options={"api_version": "v1beta", "timeout": 30000},
)

result = client.interactions.create(
    model=settings.gemini_model,
    input="Reply with exactly: Gemini ready",
)
print("Text model:", settings.gemini_model)
print("Reply:", (result.output_text or "").strip())
PY
```

Expected output:

```text
Text model: gemini-4-hydrogen
Reply: Gemini ready
```

If this fails:

| Error | Fix |
| --- | --- |
| `API key not valid` | Re-copy the key from AI Studio; make sure there are no spaces or quotes in `.env`. |
| `PERMISSION_DENIED` or `API has not been used` | Enable the Generative Language API: `gcloud services enable generativelanguage.googleapis.com --project=YOUR_PROJECT_ID`. |
| `RESOURCE_EXHAUSTED` / `429` | The key's project has no quota or billing. Link a billing account (Step 3.2). |
| Timeout | Try again; the first call can be slow. |

### 1.5 Optional: verify Gemini TTS immediately

```bash
./venv/bin/python - <<'PY'
from google import genai
from server.config import get_settings

settings = get_settings()
client = genai.Client(
    api_key=settings.gemini_api_key,
    http_options={"api_version": "v1beta", "timeout": 60000},
)
result = client.interactions.create(
    model=settings.gemini_tts_model,
    input=[{
        "type": "user_input",
        "content": [{
            "type": "text",
            "text": "नमस्कार. ही एक चाचणी आहे.",
            "annotations": [{"type": "speech_metadata", "style": "calm and clear"}],
        }],
    }],
    response_format={"type": "audio"},
    generation_config={"speech_config": [{"voice": settings.gemini_tts_voice}]},
)
data = getattr(getattr(result, "output_audio", None), "data", None)
print("TTS model:", settings.gemini_tts_model)
print("Audio payload characters:", len(data or ""))
PY
```

If the TTS call fails but the text call worked, don't block the demo: the app
falls back to a labelled demo tone and the browser's device voice. Note the
error and continue.

---

## Step 2 — Run and test locally

### 2.1 Start the app

```bash
./venv/bin/python main.py
```

Open <http://127.0.0.1:8000/>.

The header must say **Gemini live**, not **Offline demo**. If it says offline,
the app did not see the key: stop the server, re-check `.env`, and restart.

### 2.2 Test the three Gemini surfaces

**A. Text analysis**

1. Choose **Paste text**.
2. Paste any notice text, for example:

   ```text
   LEGAL NOTICE

   Under Section 138 of the Negotiable Instruments Act, 1881, a cheque of
   Rs. 75,000 issued by you was dishonoured by your bank. You are requested to
   pay the amount within 15 days of this notice, failing which legal
   proceedings will be initiated.
   ```

3. Select **Marathi** and press **Explain this notice**.
4. Confirm the summary, amount, deadline, and checklist appear.

**B. Speech**

1. In the result panel, press **Load audio**.
2. Let it prepare and play.
3. The note should say the audio came from **Gemini TTS**. If it says demo tone,
   the TTS call failed — check the server log for the reason.

**C. Dictation**

1. Press the microphone, allow microphone access, and speak for a few seconds.
2. Press **Use this transcript**.
3. Confirm Gemini Transcribe inserted text instead of the demo notice.

### 2.3 Test Gemini Vision with a real photo

Use a phone photo of any printed notice if you have one. If not, the repository
already includes two pre-rendered notice photos:

```bash
open static/samples/cheque-bounce-notice.png
open static/samples/rent-eviction-notice.png
```

Both are also linked from the **Try a sample** row on the landing page, or you
can download them from `/static/samples/...png`.

Then in the app:

1. Choose **Upload PDF or photo**.
2. Select `static/samples/cheque-bounce-notice.png`.
3. Confirm the preview appears and the PDF zoom buttons are hidden.
4. Press **Explain this notice**.
5. Confirm the result shows **Gemini Vision + rulebook** and a **Photo** badge.

### 2.4 Test the API directly (optional)

```bash
curl -s http://127.0.0.1:8000/api/health | python3 -m json.tool
```

Expected:

```json
{
  "status": "ok",
  "mode": "live",
  "gemini_configured": true
}
```

Photo upload:

```bash
curl -s -X POST http://127.0.0.1:8000/api/analyze/upload \
  -F 'file=@static/samples/cheque-bounce-notice.png;type=image/png' \
  -F 'language=mr' | python3 -m json.tool | head -40
```

### 2.5 Run the regression tests

```bash
./venv/bin/python -m unittest discover -s tests -v
./venv/bin/python scripts/smoke_test.py
```

Both should pass. Stop the server with `Ctrl+C` when you are done.

---

## Step 3 — Deploy to Cloud Run

### 3.1 Sign in and create/select a project

```bash
gcloud auth login
```

A browser opens. Sign in with the same Google account.

Create a project (the ID must be globally unique; change the suffix if needed):

```bash
export PROJECT_ID="nyayadost-demo-$(date +%Y%m%d%H%M)"
gcloud projects create "$PROJECT_ID" --name="NyayaDost Hackathon"
gcloud config set project "$PROJECT_ID"
```

If you already created a project in AI Studio, skip the create command and run:

```bash
export PROJECT_ID="YOUR_EXISTING_PROJECT_ID"
gcloud config set project "$PROJECT_ID"
```

Confirm:

```bash
gcloud config get-value project
```

### 3.2 Link billing

Cloud Run and Cloud Build require a billing account, even when you stay inside
the free tier.

```bash
gcloud billing accounts list
```

Copy the `ACCOUNT_ID` (the value in the first column) and link it:

```bash
gcloud billing projects link "$PROJECT_ID" --billing-account=YOUR_ACCOUNT_ID
```

Set a budget alert now, before any API calls:

1. Open <https://console.cloud.google.com/billing/budgets>.
2. Create a budget for this project.
3. Set the amount to ₹500 and email alerts at 50%, 90%, and 100%.

### 3.3 Enable the required APIs

```bash
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  secretmanager.googleapis.com \
  generativelanguage.googleapis.com
```

This takes one to two minutes. It only needs to be done once per project.

### 3.4 Store the keys in Secret Manager

**Gemini API key.** Paste it at the hidden prompt:

```bash
printf 'Paste Gemini API key: '
read -s GEMINI_KEY; echo
printf '%s' "$GEMINI_KEY" | gcloud secrets create gemini-api-key --data-file=-
unset GEMINI_KEY
```

If the secret already exists, add a new version instead:

```bash
printf 'Paste Gemini API key: '
read -s GEMINI_KEY; echo
printf '%s' "$GEMINI_KEY" | gcloud secrets versions add gemini-api-key --data-file=-
unset GEMINI_KEY
```

**Encryption key** for saved cases:

```bash
./venv/bin/python -c \
  "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode(), end='')" \
  | gcloud secrets create app-encryption-key --data-file=-
```

If it already exists:

```bash
./venv/bin/python -c \
  "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode(), end='')" \
  | gcloud secrets versions add app-encryption-key --data-file=-
```

> Rotating the encryption key makes previously saved cases unreadable. For a
> demo that is acceptable. Do not rotate it after saving cases you want to keep.

### 3.5 Let the Cloud Run runtime read the secrets

Cloud Run runs as the Compute Engine default service account. Grant it access
to both secrets:

```bash
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')
RUNTIME_SA="${PROJECT_NUMBER}-compute@developer.gserviceaccount.com"

for secret in gemini-api-key app-encryption-key; do
  gcloud secrets add-iam-policy-binding "$secret" \
    --member="serviceAccount:${RUNTIME_SA}" \
    --role="roles/secretmanager.secretAccessor"
done
```

### 3.6 Deploy

```bash
gcloud run deploy nyayadost \
  --source . \
  --region asia-south1 \
  --allow-unauthenticated \
  --memory 1Gi \
  --cpu 1 \
  --timeout 300 \
  --min-instances 0 \
  --max-instances 1 \
  --set-secrets GEMINI_API_KEY=gemini-api-key:latest,APP_ENCRYPTION_KEY=app-encryption-key:latest \
  --set-env-vars APP_ENV=development,APP_HOST=0.0.0.0,DATABASE_URL=sqlite:////tmp/nyayadost.db,OBJECT_STORE=local,OBJECT_STORE_DIR=/tmp/objects,OTP_DEV_MODE=true
```

The first deploy can take 3–5 minutes. If it asks to create an Artifact Registry
repository, answer **Yes**.

`APP_ENV=development` and SQLite in `/tmp` are deliberate demo settings:

- OTP login works without an SMS provider.
- Saved cases disappear on a cold start.
- Rate limiting falls back to per-process memory.
- The public scan → explain → listen flow works normally.

Do not describe this as a production deployment.

### 3.7 Get the URL and verify live mode

```bash
SERVICE_URL=$(gcloud run services describe nyayadost \
  --region asia-south1 \
  --format='value(status.url)')
echo "$SERVICE_URL"
```

Open that URL. Then check the API:

```bash
curl -s "$SERVICE_URL/api/health" | python3 -m json.tool
```

Required result:

```json
{
  "status": "ok",
  "mode": "live",
  "gemini_configured": true
}
```

If `mode` is `offline-demo`, the secret did not reach the container. See
troubleshooting below.

Test the deployed photo flow:

```bash
curl -s -X POST "$SERVICE_URL/api/analyze/upload" \
  -F 'file=@static/samples/cheque-bounce-notice.png;type=image/png' \
  -F 'language=mr' | python3 -m json.tool | head -40
```

### 3.8 Redeploy after code changes

This is the two-minute command you will use during the hackathon:

```bash
gcloud run deploy nyayadost \
  --source . \
  --region asia-south1 \
  --quiet
```

Everything else is remembered by Cloud Run.

---

## Troubleshooting

### `gcloud` says the project does not exist

Project IDs are globally unique. Create a new one with a different suffix:

```bash
export PROJECT_ID="nyayadost-demo-$(date +%s)"
gcloud projects create "$PROJECT_ID" --name="NyayaDost Hackathon"
gcloud config set project "$PROJECT_ID"
```

Then repeat from Step 3.2.

### Billing is not enabled

Symptom: `Cloud Run API has not been used` or `billing disabled`.

```bash
gcloud billing accounts list
gcloud billing projects link "$PROJECT_ID" --billing-account=YOUR_ACCOUNT_ID
```

### Secret not found or permission denied

Check the secret exists in the same project:

```bash
gcloud secrets list
gcloud secrets versions access latest --secret=gemini-api-key | wc -c
```

Check the runtime service account has access:

```bash
gcloud secrets get-iam-policy gemini-api-key
```

Re-run the IAM binding in Step 3.5.

### The service starts but says `offline-demo`

Check the deployed environment:

```bash
gcloud run services describe nyayadost \
  --region asia-south1 \
  --format='yaml(spec.template.spec.containers[0].env)'
```

`GEMINI_API_KEY` must be a secret reference, not a literal. If it is missing,
redeploy with the `--set-secrets` flag from Step 3.6.

### Container failed to start

Read the logs:

```bash
gcloud run services logs read nyayadost --region asia-south1 --limit=80
```

Common causes:

- `APP_ENCRYPTION_KEY` missing in production mode.
- A typo in `DATABASE_URL`.
- A dependency failed to install during the build.

### The first request times out

Cold start + Vision can take 10–20 seconds. The deploy sets `--timeout 300`, so
retry once. For a demo, do not enable `--min-instances 1` unless you accept the
cost.

### Local browser shows `Offline demo`

The server read `.env` at startup. Stop it with `Ctrl+C`, confirm the key line,
and start it again. The key is never read from the browser.

### Photo upload returns `503 vision_not_configured`

The key is missing or the client failed to initialise. Check the server log.

### Photo upload returns `502 vision_failed`

The Gemini call itself failed. Common causes:

- Key invalid or restricted.
- Quota exhausted.
- Image format unsupported.
- Network blocked on the venue Wi-Fi.

The app deliberately returns a clear error instead of pretending the photo was
read.

---

## Final submission checklist

- [ ] Public GitHub repo, no `.env`, no keys.
- [ ] Live Cloud Run URL opens in an incognito window on mobile data.
- [ ] `/api/health` shows `"mode": "live"`.
- [ ] A phone photo of a printed notice works end to end.
- [ ] Gemini TTS plays in Marathi, Hindi, and English.
- [ ] 1–2 minute demo video recorded and public/unlisted.
- [ ] Submission description from `docs/hackathon-submission.md` pasted in.
