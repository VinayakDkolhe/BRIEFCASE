# NyayaDost — working notes for AI agents

## Product

NyayaDost is a civic-document explainer: a user photographs, uploads, pastes, or
dictates an Indian legal or civic notice, and gets a plain-language explanation,
the reply deadline, a checklist, and a reply draft in one of seven languages.

Built for **Build with Gemini: Pune Metro Edition** (GDG Pune), **Civic/Community**
theme. The legal analysis is deterministic; Gemini handles the multimodal layer.

## Stack

- FastAPI in `server/`, entry point `main.py` / `server/main.py`.
- Framework-free HTML/CSS/JS in `templates/` and `static/`.
- `server/services/gemini_service.py` — the only place that calls Gemini.
- Accounts, saved cases, encryption, OCR, workers are optional and must never
  block the public explainer.

## Provider rules

- Models: `gemini-4-hydrogen` (vision + text), `gemini-3.8-flash-tts`,
  `gemini-3.5-transcribe`, `gemini-4-live`. Do not invent model IDs.
- If a text/vision model returns `503` or times out, fall through
  `GEMINI_FALLBACK_MODELS` (`gemini-3.6-flash`, `gemini-3.5-flash`) before the
  offline fallback. Never retry a busy model for minutes.
- SDK: `google-genai >= 3.7.0`, Interactions API (`client.interactions.create`).
- Every Gemini call must have a deterministic offline fallback and must label
  itself `is_mock` / `degraded` honestly. Never present demo audio or a
  phrasebook as real Gemini output.
- Never put an API key in the browser. Live API uses ephemeral tokens.

## Change rules

- Keep the public `/api/analyze`, `/api/analyze/upload`, `/api/translate`,
  `/api/tts`, and `/api/stt` contracts stable; the frontend depends on them.
- Run `./venv/bin/python -m unittest discover -s tests -v` and
  `./venv/bin/python scripts/smoke_test.py` after changes.
- Do not commit `.env`, `.dev_secret`, `data/`, or generated audio.
- Do not change `server/services/simplifier.py` rules without a regression test.
