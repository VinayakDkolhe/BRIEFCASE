# Hackathon submission — NyayaDost + Gemini

**Event:** Build with Gemini: Pune Metro Edition (GDG Pune), 5 December 2026
**Theme:** Civic/Community (secondary: Education)
**Repo:** `https://github.com/YOUR_HANDLE/nyayadost`
**Live URL:** `https://nyayadost-XXXX.asia-south1.run.app`

## One-line pitch

Point your phone at an Indian legal notice and NyayaDost explains it in plain
language, reads it aloud in your language, and turns the reply deadline into a
checklist — powered entirely by Gemini.

## Why this fits the theme

Pune runs on paper. Rent notices, society letters, traffic challans, municipal
notices, and metro penalty slips arrive in English legalese or dense Marathi,
and most people cannot afford to have each one read by a lawyer. NyayaDost is
civic infrastructure: it turns an official document into a next step anyone can
act on, in the language they actually speak.

The same pipeline covers metro penalty notices and civic complaints, so the app
is not tied to one document type.

## Gemini usage

| Feature | Gemini product | What it does |
| --- | --- | --- |
| Photo input | **Gemini Vision** (`gemini-4-hydrogen`) | Reads every visible character on a photographed notice, including Devanagari, Tamil, Telugu, Bengali, Gujarati, and Hindi. |
| Translation | **Gemini** (`gemini-4-hydrogen`) | Translates the explanation into any of the seven supported languages while preserving amounts, dates, and names. |
| Spoken explanation | **Gemini TTS** (`gemini-3.8-flash-tts`) | Reads the explanation aloud for low-literacy and visually impaired users. |
| Dictation | **Gemini Transcribe** (`gemini-3.5-transcribe`) | Lets a user speak the notice or ask a follow-up instead of typing. |
| Real-time voice (stretch) | **Gemini Live** (`gemini-4-live`) | Reserved for a conversational mode; not required for the core demo. |

The deterministic rulebook still does the legal analysis. Gemini handles the
multimodal edges: reading the photo, translating, speaking, and listening. That
keeps the demo reliable and makes every AI call independently replaceable.

## Description (submission copy, under 250 words)

> **NyayaDost turns an official notice into a next step.**
>
> In India, a legal notice can arrive as a rented flat's eviction letter, a
> cheque-bounce notice, a municipal penalty, or a metro fine. It is written in
> legalese, often in a language the reader does not use, and it usually carries
> a deadline that decides what happens next.
>
> NyayaDost is a camera-first civic explainer. Photograph the notice. Gemini
> Vision reads every language on the page — English, Hindi, Marathi, Gujarati,
> Tamil, Telugu, or Bengali. The app returns a plain-language summary, the exact
> reply deadline, a printable checklist, a glossary, and a reply draft. Tap once
> and Gemini TTS reads the whole answer aloud. Speak instead of typing and Gemini
> Transcribe handles the dictation.
>
> The legal reasoning is a deterministic, auditable rulebook for nine notice
> families, so answers are repeatable and never invented. Gemini handles the
> multimodal layer: seeing, translating, speaking, and listening. If the API is
> unavailable, the app falls back to a labelled offline demo instead of failing.
> It always shows whether it is live or in demo mode.
>
> Built for the Civic/Community theme with Gemini Vision, Gemini TTS, Gemini
> Transcribe, FastAPI, and Google Cloud Run — and designed for the people who
> most often have to face a legal notice alone.

## 90-second demo script

1. **0:00–0:10** — “This is a real cheque-bounce notice. Most people cannot tell
   what it demands or when.” Show the paper.
2. **0:10–0:25** — Upload a photo in the app. Point out the **Gemini Vision**
   badge and the extracted text.
3. **0:25–0:40** — Show the summary, the amount, and the deadline countdown.
4. **0:40–0:55** — Switch to Marathi. Press **Listen**. Let Gemini TTS speak.
5. **0:55–1:10** — Press the microphone, dictate a question, show the transcript.
6. **1:10–1:25** — Save the case, show the reminder, open the reply draft.
7. **1:25–1:30** — Show `/api/health` reporting `mode: live` and the Cloud Run URL.

Have a recorded version of this video ready. Venue Wi-Fi is the biggest risk.

## Before submitting

- [ ] `GEMINI_API_KEY` is in Secret Manager, not in the repo.
- [ ] `git log -p | grep -i "api_key\|gemini"` shows no secret.
- [ ] `GET /api/health` returns `"mode": "live"` on the public URL.
- [ ] The public URL opens with mobile data and no login.
- [ ] A photo upload works from a phone camera, not just a desktop file picker.
- [ ] The repo README has the live URL, model IDs, and local run steps.
- [ ] The 1–2 minute video is public or unlisted, with audio.
- [ ] The description above is pasted into the submission form.
