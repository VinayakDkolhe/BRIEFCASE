// @ts-check

const SCENARIOS = {
  "cheque-photo": {
    kind: "image",
    imageUrl: "/static/samples/cheque-bounce-notice.png",
    filename: "cheque-bounce-notice.png",
    language: "mr",
    question: "What happens if I cannot pay the full amount within 15 days?",
  },
  "rent-photo": {
    kind: "image",
    imageUrl: "/static/samples/rent-eviction-notice.png",
    filename: "rent-eviction-notice.png",
    language: "hi",
    question: "Can the landlord force me out immediately before the 30 days end?",
  },
  "loan-text": {
    kind: "sample",
    sampleIndex: 2,
    language: "mr",
    question: "Can recovery agents visit my shop without written bank authorization?",
  },
  "consumer-text": {
    kind: "sample",
    sampleIndex: 3,
    language: "en",
    question: "How do I file on e-Daakhil if the company ignores this notice?",
  },
};

let activeScenario = "cheque-photo";
let timerSeconds = 90;
/** @type {number | null} */
let timerInterval = null;

/**
 * @param {string} id
 * @returns {HTMLElement}
 */
function elById(id) {
  const node = document.getElementById(id);
  if (!node) throw new Error("Missing #" + id);
  return node;
}

function setTrace(stage, stateName, text) {
  const row = document.querySelector('#trace-list li[data-trace="' + stage + '"]');
  if (!row) return;
  row.classList.remove("is-running", "is-done", "is-error");
  if (stateName) row.classList.add("is-" + stateName);
  const span = row.querySelector("span");
  if (span) span.textContent = text;
}

async function fetchJson(url, options = {}) {
  const res = await fetch(url, options);
  const payload = await res.json();
  if (!res.ok || (payload && payload.ok === false)) {
    const msg = payload && payload.error ? payload.error.message : "Request failed";
    throw new Error(msg);
  }
  return payload;
}

async function loadTelemetry() {
  const grid = elById("stack-grid");
  const chip = elById("demo-mode-chip");
  try {
    const data = await fetchJson("/api/demo/telemetry");
    chip.textContent = data.mode === "live" ? "Gemini Live" : "Offline Demo";
    chip.classList.toggle("is-live", data.mode === "live");
    grid.textContent = "";
    for (const feat of data.features || []) {
      const card = document.createElement("article");
      card.className = "stack-item";
      const top = document.createElement("div");
      top.className = "stack-item-top";
      const title = document.createElement("strong");
      title.textContent = feat.product;
      const badge = document.createElement("span");
      badge.className = "mode-chip " + (feat.mode === "live" ? "is-live" : "");
      badge.textContent = feat.mode === "live" ? "Live" : "Fallback";
      top.appendChild(title);
      top.appendChild(badge);
      const model = document.createElement("div");
      model.className = "stack-item-model";
      model.textContent = feat.model;
      const desc = document.createElement("p");
      desc.textContent = feat.description;
      card.appendChild(top);
      card.appendChild(model);
      card.appendChild(desc);
      grid.appendChild(card);
    }
  } catch (err) {
    chip.textContent = "Telemetry error";
  }
}

function bindScenarios() {
  document.querySelectorAll("[data-scenario]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = /** @type {HTMLElement} */ (btn).dataset.scenario || "cheque-photo";
      activeScenario = id;
      document.querySelectorAll("[data-scenario]").forEach((other) => {
        other.classList.toggle("is-active", other === btn);
      });
    });
  });

  document.querySelectorAll("[data-cue]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const cue = /** @type {HTMLElement} */ (btn).dataset.cue || "";
      elById("pitch-cue-text").textContent = cue;
    });
  });
}

function bindTimer() {
  const clock = elById("pitch-clock");
  const startBtn = elById("timer-start");
  const resetBtn = elById("timer-reset");

  function renderClock() {
    const m = String(Math.floor(timerSeconds / 60)).padStart(2, "0");
    const s = String(timerSeconds % 60).padStart(2, "0");
    clock.textContent = m + ":" + s;
  }

  startBtn.addEventListener("click", () => {
    if (timerInterval !== null) {
      window.clearInterval(timerInterval);
      timerInterval = null;
      startBtn.textContent = "Resume";
      return;
    }
    startBtn.textContent = "Pause";
    timerInterval = window.setInterval(() => {
      if (timerSeconds > 0) {
        timerSeconds -= 1;
        renderClock();
      } else if (timerInterval !== null) {
        window.clearInterval(timerInterval);
        timerInterval = null;
        startBtn.textContent = "Done";
      }
    }, 1000);
  });

  resetBtn.addEventListener("click", () => {
    if (timerInterval !== null) {
      window.clearInterval(timerInterval);
      timerInterval = null;
    }
    timerSeconds = 90;
    startBtn.textContent = "Start 90s";
    renderClock();
  });
}

async function runFullPipeline() {
  const btn = elById("run-pipeline-btn");
  const status = elById("pipeline-status");
  btn.setAttribute("disabled", "");
  btn.textContent = "Running…";
  const totalStart = performance.now();
  const cfg = SCENARIOS[activeScenario] || SCENARIOS["cheque-photo"];

  ["vision", "analyze", "translate", "tts", "ask"].forEach((s) => setTrace(s, "", "Waiting…"));
  elById("demo-vision-box").setAttribute("hidden", "");
  elById("demo-output-empty").removeAttribute("hidden");
  elById("demo-output-root").setAttribute("hidden", "");

  try {
    let analysis;
    if (cfg.kind === "image") {
      setTrace("vision", "running", "Fetching sample notice photo & calling Gemini Vision + Cloud Vision…");
      const imgResp = await fetch(cfg.imageUrl);
      const blob = await imgResp.blob();
      const file = new File([blob], cfg.filename, { type: "image/png" });

      const vForm = new FormData();
      vForm.append("file", file, cfg.filename);
      vForm.append("language", cfg.language);
      const vStart = performance.now();
      const vision = await fetchJson("/api/vision/inspect", { method: "POST", body: vForm });
      const vMs = Math.round(performance.now() - vStart);
      setTrace(
        "vision",
        "done",
        vision.gemini_model + " + " + vision.cloud_vision_provider + " (" + (vision.blocks || []).length + " boxes, " + vMs + " ms)"
      );

      const previewImg = /** @type {HTMLImageElement} */ (elById("demo-vision-img"));
      previewImg.src = cfg.imageUrl;
      const overlay = elById("demo-vision-overlays");
      overlay.textContent = "";
      (vision.blocks || []).forEach((b, idx) => {
        const box = document.createElement("div");
        box.className = "vision-box";
        box.style.left = (b.x * 100).toFixed(2) + "%";
        box.style.top = (b.y * 100).toFixed(2) + "%";
        box.style.width = (b.width * 100).toFixed(2) + "%";
        box.style.height = (b.height * 100).toFixed(2) + "%";
        box.title = b.text;
        if (idx < 5) {
          const tag = document.createElement("span");
          tag.className = "vision-box-tag";
          tag.textContent = b.confidence > 0 ? Math.round(b.confidence * 100) + "%" : "Block " + (idx + 1);
          box.appendChild(tag);
        }
        overlay.appendChild(box);
      });
      elById("demo-vision-box").removeAttribute("hidden");

      setTrace("analyze", "running", "Running Gemini Vision upload + deterministic legal rulebook…");
      const aForm = new FormData();
      aForm.append("file", file, cfg.filename);
      aForm.append("language", cfg.language);
      const aStart = performance.now();
      try {
        analysis = await fetchJson("/api/analyze/upload", { method: "POST", body: aForm });
      } catch (uploadErr) {
        const bootstrap = await fetchJson("/api/bootstrap?language=" + encodeURIComponent(cfg.language));
        const fallbackSample = bootstrap.samples[0];
        analysis = await fetchJson("/api/analyze", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            text: fallbackSample.text,
            language: cfg.language,
            source_name: cfg.filename + " (offline sample fallback)",
          }),
        });
      }
      setTrace(
        "analyze",
        "done",
        analysis.notice_type_label_en + " (" + Math.round(analysis.confidence * 100) + "% match, " + Math.round(performance.now() - aStart) + " ms)"
      );
    } else {
      setTrace("vision", "done", "Skipped (text scenario selected)");
      setTrace("analyze", "running", "Loading scenario & running deterministic legal rulebook…");
      const bootstrap = await fetchJson("/api/bootstrap?language=" + encodeURIComponent(cfg.language));
      const sample = bootstrap.samples[cfg.sampleIndex] || bootstrap.samples[0];
      const aStart = performance.now();
      analysis = await fetchJson("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: sample.text, language: cfg.language, source_name: sample.title }),
      });
      setTrace(
        "analyze",
        "done",
        analysis.notice_type_label_en + " (" + Math.round(analysis.confidence * 100) + "% match, " + Math.round(performance.now() - aStart) + " ms)"
      );
    }

    // Stage 3: Translation
    setTrace("translate", "running", "Calling Gemini translation into " + cfg.language.toUpperCase() + "…");
    const tStart = performance.now();
    const tr = await fetchJson("/api/translate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: analysis.original_text.slice(0, 700),
        target_language: cfg.language,
        source_language: "auto",
      }),
    });
    setTrace(
      "translate",
      "done",
      tr.provider + " (" + (tr.is_mock ? "offline fallback" : "live") + ", " + Math.round(performance.now() - tStart) + " ms)"
    );

    // Stage 4: TTS
    setTrace("tts", "running", "Generating accessible speech with Gemini TTS…");
    const ttsStart = performance.now();
    const tts = await fetchJson("/api/tts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: analysis.tts_text, language: cfg.language, speaker: "Kore", pace: 1 }),
    });
    setTrace(
      "tts",
      "done",
      tts.provider + " (" + (tts.is_mock ? "demo tone" : "live") + ", " + Math.round(performance.now() - ttsStart) + " ms)"
    );

    // Stage 5: Grounded Q&A
    setTrace("ask", "running", "Asking Gemini a citizen follow-up question…");
    const qaStart = performance.now();
    const qa = await fetchJson("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question: cfg.question,
        notice_text: analysis.original_text,
        language: cfg.language,
        notice_type: analysis.notice_type,
        summary_body: analysis.summary_body,
      }),
    });
    setTrace(
      "ask",
      "done",
      qa.model + " (" + (qa.is_mock ? "offline fallback" : "live") + ", " + Math.round(performance.now() - qaStart) + " ms)"
    );

    // Render Output Preview
    elById("demo-output-empty").setAttribute("hidden", "");
    elById("demo-output-root").removeAttribute("hidden");
    elById("output-mode-badge").textContent = analysis.mode;
    elById("demo-notice-type").textContent = analysis.notice_type_label;
    const firstDeadline = (analysis.deadlines || [])[0];
    elById("demo-deadline").textContent = firstDeadline
      ? firstDeadline.date_display + " (" + firstDeadline.days_remaining + "d left)"
      : "No date stated";
    elById("demo-lang").textContent = cfg.language.toUpperCase();
    elById("demo-summary").textContent = analysis.summary_body;

    if (cfg.language !== "en") {
      elById("demo-translation-card").removeAttribute("hidden");
      elById("demo-translation").textContent = tr.translated_text;
    } else {
      elById("demo-translation-card").setAttribute("hidden", "");
    }

    const audioEl = /** @type {HTMLAudioElement} */ (elById("demo-audio"));
    const bin = window.atob(tts.audio_base64 || "");
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
    const audioUrl = URL.createObjectURL(new Blob([bytes], { type: tts.mime_type || "audio/wav" }));
    audioEl.src = audioUrl;
    elById("demo-audio-note").textContent = tts.warning || "Generated by Gemini TTS (" + tts.speaker + ").";

    elById("demo-qa").textContent = "Q: " + cfg.question + "\n\nA: " + qa.answer;
    if (firstDeadline && firstDeadline.date) {
      const compact = firstDeadline.date.replace(/-/g, "");
      const gcal = /** @type {HTMLAnchorElement} */ (elById("demo-gcal-link"));
      gcal.href =
        "https://calendar.google.com/calendar/render?action=TEMPLATE&text=" +
        encodeURIComponent(analysis.notice_type_label_en + " Deadline") +
        "&dates=" + compact + "/" + compact;
    }

    const totalMs = Math.round(performance.now() - totalStart);
    elById("trace-total-ms").textContent = totalMs + " ms total";
    status.textContent = "Pipeline completed in " + totalMs + " ms.";
  } catch (err) {
    status.textContent = "Pipeline error: " + (err && err.message ? err.message : "unknown error");
  } finally {
    btn.removeAttribute("disabled");
    btn.textContent = "Run Full Google Pipeline";
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const toggle = document.getElementById("theme-toggle");
  if (toggle) {
    toggle.addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      try {
        window.localStorage.setItem("nyayadost.theme", next);
      } catch (e) {}
    });
  }
  bindScenarios();
  bindTimer();
  elById("refresh-telemetry").addEventListener("click", loadTelemetry);
  elById("run-pipeline-btn").addEventListener("click", runFullPipeline);
  loadTelemetry();
});
