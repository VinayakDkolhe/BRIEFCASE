// @ts-check
/* global MediaRecorder, AudioContext, webkitAudioContext, SpeechSynthesisUtterance */

/**
 * NyayaDost frontend.
 *
 * The app is deliberately framework-free: one state object, small render
 * functions, and a single API helper that turns every failure into a
 * citizen-friendly message. All user or API text is inserted with
 * textContent, never innerHTML.
 */

/** @typedef {{ code: string, english_name: string, native_name: string, tts_lang: string }} LanguageOption */
/** @typedef {{ id: string, label: string, label_en: string, statute: string, severity: string }} NoticeTypeOption */
/** @typedef {{ max_upload_mb: number, max_text_chars: number, max_tts_chars: number, max_pdf_pages: number }} AppLimits */
/** @typedef {{ version: string, mode: string, gemini_configured: boolean, languages: LanguageOption[], notice_types: NoticeTypeOption[], limits: AppLimits, generated_at: string }} BootstrapData */

const STORAGE = {
  theme: "nyayadost.theme",
  language: "nyayadost.language",
  checksPrefix: "nyayadost.checks.",
};

const TTS_LANG = {
  en: "en-IN",
  hi: "hi-IN",
  mr: "mr-IN",
  gu: "gu-IN",
  ta: "ta-IN",
  te: "te-IN",
  bn: "bn-IN",
};

const state = {
  /** @type {BootstrapData | null} */
  bootstrap: null,
  language: readStorage(STORAGE.language) || "en",
  theme: document.documentElement.getAttribute("data-theme") || "light",
  inputMode: "text",
  /** @type {File | null} */
  selectedFile: null,
  /** @type {File[]} */
  selectedFiles: [],
  /** @type {string[]} */
  multiUrls: [],
  /** @type {string | null} */
  pdfUrl: null,
  /** @type {any} */
  analysis: null,
  /** @type {any} */
  guide: null,
  guideType: "cheque_bounce",
  guideLanguage: readStorage(STORAGE.language) || "en",
  /** @type {any} */
  aidOptions: null,
  /** @type {string | null} */
  aidState: null,
  /** @type {any} */
  legalAidQuery: null,
  recording: {
    /** @type {MediaRecorder | null} */
    recorder: null,
    /** @type {MediaStream | null} */
    stream: null,
    /** @type {Blob[]} */
    chunks: [],
    /** @type {number | null} */
    timer: null,
    startedAt: 0,
    /** @type {Blob | null} */
    blob: null,
  },
  audio: {
    /** @type {HTMLAudioElement | null} */
    element: null,
    /** @type {string | null} */
    url: null,
    /** @type {string | null} */
    analysisId: null,
    /** @type {number[]} */
    peaks: [],
  },
  speaking: false,
  account: {
    /** @type {any} */
    user: null,
    loaded: false,
    pendingPhone: "",
    busy: false,
  },
  cases: {
    /** @type {any[]} */
    items: [],
    /** @type {any} */
    detail: null,
    loading: false,
    pollTimer: null,
    pollAttempts: 0,
    audioJobId: null,
  },
};

let toastTimer = null;
let stageTimer = null;

/* --------------------------------------------------------------------------
   Small DOM and utility helpers
   -------------------------------------------------------------------------- */

/**
 * @param {string} id
 * @returns {HTMLElement}
 */
function byId(id) {
  const node = document.getElementById(id);
  if (!node) {
    throw new Error("Missing element #" + id);
  }
  return node;
}

/**
 * @param {string} id
 * @returns {HTMLInputElement}
 */
function inputById(id) {
  return /** @type {HTMLInputElement} */ (byId(id));
}

/**
 * @param {string} id
 * @returns {HTMLSelectElement}
 */
function selectById(id) {
  return /** @type {HTMLSelectElement} */ (byId(id));
}

/**
 * @param {string} id
 * @returns {HTMLTextAreaElement}
 */
function textareaById(id) {
  return /** @type {HTMLTextAreaElement} */ (byId(id));
}

/**
 * @param {string} tag
 * @param {string} [className]
 * @param {string} [text]
 * @returns {HTMLElement}
 */
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (typeof text === "string") node.textContent = text;
  return node;
}

/**
 * @param {string} id
 * @param {string} text
 */
function setText(id, text) {
  const node = document.getElementById(id);
  if (node) node.textContent = text;
}

/**
 * Look up a localized UI string with English/default fallback.
 * @param {string} key
 * @param {string} [fallback=""]
 * @returns {string}
 */
function uiText(key, fallback = "") {
  const catalog = /** @type {Record<string, Record<string, string>> | undefined} */ (
    /** @type {any} */ (window).BRIEFCASE_I18N
  );
  if (!catalog) return fallback;
  const dict = catalog[state.language] || catalog.en;
  if (dict && dict[key]) return dict[key];
  if (catalog.en && catalog.en[key]) return catalog.en[key];
  return fallback;
}

/**
 * @param {string} id
 * @param {boolean} visible
 */
function show(id, visible) {
  const node = byId(id);
  if (visible) node.removeAttribute("hidden");
  else node.setAttribute("hidden", "");
}

/**
 * @param {string} key
 * @returns {string | null}
 */
function readStorage(key) {
  try {
    return window.localStorage.getItem(key);
  } catch (error) {
    return null;
  }
}

/**
 * @param {string} key
 * @param {string} value
 */
function writeStorage(key, value) {
  try {
    window.localStorage.setItem(key, value);
  } catch (error) {
    /* Private browsing may block storage. The app still works. */
  }
}

/**
 * @param {number} ms
 * @returns {Promise<void>}
 */
function delay(ms) {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

/**
 * @param {string} template
 * @param {Record<string, string | number>} values
 * @returns {string}
 */
function formatTemplate(template, values) {
  let result = template;
  for (const key of Object.keys(values)) {
    result = result.split("{" + key + "}").join(String(values[key]));
  }
  return result;
}

/**
 * @param {string} message
 * @param {"info" | "success" | "error"} [kind]
 */
function showToast(message, kind = "info") {
  const toast = byId("toast");
  toast.textContent = message;
  toast.className = "toast is-visible" + (kind === "error" ? " is-error" : kind === "success" ? " is-success" : "");
  toast.removeAttribute("hidden");
  if (toastTimer !== null) window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => {
    toast.classList.remove("is-visible");
    window.setTimeout(() => toast.setAttribute("hidden", ""), 220);
  }, 4200);
}

/**
 * @param {string} message
 * @param {string} [hint]
 * @param {"error" | "info"} [kind]
 */
function showInputError(message, hint, kind = "error") {
  const box = byId("input-error");
  box.textContent = "";
  const strong = el("strong", "", kind === "info" ? "A note on this result" : "We need a small correction");
  const body = el("span", "", message);
  box.appendChild(strong);
  box.appendChild(body);
  if (hint) {
    const hintNode = el("p", "field-hint", hint);
    box.appendChild(hintNode);
  }
  box.className = "inline-alert" + (kind === "info" ? " is-info" : "");
  box.removeAttribute("hidden");
}

function clearInputError() {
  const box = byId("input-error");
  box.textContent = "";
  box.setAttribute("hidden", "");
}

class ApiError extends Error {
  /**
   * @param {string} message
   * @param {{ hint?: string, code?: string, status?: number }} [options]
   */
  constructor(message, options = {}) {
    super(message);
    this.name = "ApiError";
    this.hint = options.hint || "";
    this.code = options.code || "network_error";
    this.status = options.status || 0;
  }
}

let activeApiLoads = 0;
/** @type {number | null} */
let loaderShowTimer = null;

function beginMiniBriefcaseLoad() {
  activeApiLoads += 1;
  if (loaderShowTimer !== null) return;
  loaderShowTimer = window.setTimeout(() => {
    loaderShowTimer = null;
    if (activeApiLoads > 0) {
      const loader = document.getElementById("mini-briefcase-loader");
      if (loader) loader.removeAttribute("hidden");
    }
  }, 110);
}

function endMiniBriefcaseLoad() {
  activeApiLoads = Math.max(0, activeApiLoads - 1);
  if (activeApiLoads === 0) {
    if (loaderShowTimer !== null) {
      window.clearTimeout(loaderShowTimer);
      loaderShowTimer = null;
    }
    const loader = document.getElementById("mini-briefcase-loader");
    if (loader) loader.setAttribute("hidden", "");
  }
}

/**
 * Fetch JSON with a timeout and a single, friendly error shape.
 * @param {string} path
 * @param {RequestInit & { timeout?: number, quiet?: boolean }} [options]
 * @returns {Promise<any>}
 */
async function api(path, options = {}) {
  const { timeout = 30000, quiet = false, ...init } = options;
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeout);
  const headers = new Headers(init.headers || {});
  if (!headers.has("Accept")) headers.set("Accept", "application/json");

  if (!quiet) beginMiniBriefcaseLoad();
  try {
    const response = await fetch(path, { ...init, headers, signal: controller.signal });
    const raw = await response.text();
    let payload = null;
    if (raw) {
      try {
        payload = JSON.parse(raw);
      } catch (error) {
        payload = null;
      }
    }

    if (!response.ok || (payload && payload.ok === false)) {
      const detail = payload && payload.error ? payload.error : null;
      throw new ApiError(
        detail && detail.message
          ? detail.message
          : "The request could not be completed. Please try again.",
        {
          hint: detail && detail.hint ? detail.hint : "",
          code: detail && detail.code ? detail.code : "http_error",
          status: response.status,
        }
      );
    }
    return payload;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (error && error.name === "AbortError") {
      throw new ApiError("NyayaDost took too long to respond.", {
        hint: "Check your connection and try again. A smaller PDF or pasted text is often faster.",
        code: "timeout",
      });
    }
    throw new ApiError("We could not reach NyayaDost.", {
      hint: "Check your internet connection and try again. Nothing you typed has been sent anywhere else.",
      code: "network_error",
    });
  } finally {
    window.clearTimeout(timer);
    if (!quiet) endMiniBriefcaseLoad();
  }
}

/* --------------------------------------------------------------------------
   Theme
   -------------------------------------------------------------------------- */

/**
 * @param {string} theme
 */
function applyTheme(theme) {
  const next = theme === "dark" ? "dark" : "light";
  state.theme = next;
  document.documentElement.setAttribute("data-theme", next);
  writeStorage(STORAGE.theme, next);

  const toggle = byId("theme-toggle");
  toggle.setAttribute("aria-pressed", String(next === "dark"));
  toggle.setAttribute("aria-label", next === "dark" ? "Switch to light mode" : "Switch to dark mode");

  const metas = document.querySelectorAll('meta[name="theme-color"]');
  metas.forEach((meta) => {
    meta.setAttribute("content", next === "dark" ? "#140E0A" : "#FBF9F4");
  });

  if (state.audio.peaks.length) drawWaveform(state.audio.peaks);
}

function bindTheme() {
  applyTheme(state.theme);
  byId("theme-toggle").addEventListener("click", () => {
    applyTheme(state.theme === "dark" ? "light" : "dark");
  });
}

/* --------------------------------------------------------------------------
   Bootstrap
   -------------------------------------------------------------------------- */

/**
 * @param {HTMLSelectElement} select
 * @param {Array<{ value: string, label: string }>} options
 * @param {string} selected
 */
function populateSelect(select, options, selected) {
  select.textContent = "";
  for (const item of options) {
    const option = document.createElement("option");
    option.value = item.value;
    option.textContent = item.label;
    if (item.value === selected) option.selected = true;
    select.appendChild(option);
  }
}

/**
 * @param {BootstrapData} data
 */
function applyBootstrap(data) {
  state.bootstrap = data;

  const modeChip = document.getElementById("mode-chip");
  const modeText = data.mode === "live"
    ? uiText("modeLive", "Gemini live")
    : uiText("modeOffline", "Offline demo");
  if (modeChip) {
    modeChip.textContent = modeText;
    modeChip.classList.toggle("is-live", data.mode === "live");
    modeChip.removeAttribute("hidden");
  }
  const mobileModeChip = document.getElementById("mobile-mode-chip");
  if (mobileModeChip) {
    mobileModeChip.textContent = modeText;
    mobileModeChip.classList.toggle("is-live", data.mode === "live");
    mobileModeChip.removeAttribute("hidden");
  }

  setText(
    "footer-mode",
    data.mode === "live"
      ? uiText("modeLive", "Gemini live")
      : uiText("modeOffline", "Offline demo") + " · " + uiText("modeOfflineRulebook", "Offline rulebook")
  );
  setText("footer-version", "v" + data.version);
  setText("upload-limit", String(data.limits.max_upload_mb));

  const languageSelect = selectById("language-select");
  const languageOptions = data.languages.map((language) => ({
    value: language.code,
    label: language.native_name + " · " + language.english_name,
  }));
  const known = data.languages.some((language) => language.code === state.language);
  if (!known) state.language = "en";
  populateSelect(languageSelect, languageOptions, state.language);
  const headerLangSelect = document.getElementById("header-language-select");
  if (headerLangSelect) {
    populateSelect(/** @type {HTMLSelectElement} */ (headerLangSelect), languageOptions, state.language);
  }
  const mobileLangSelect = document.getElementById("mobile-language-select");
  if (mobileLangSelect) {
    populateSelect(/** @type {HTMLSelectElement} */ (mobileLangSelect), languageOptions, state.language);
  }
  syncLanguagePills();
  applyWebsiteLanguage(state.language);

  const guideLanguage = selectById("guide-language");
  const guideKnown = data.languages.some((language) => language.code === state.guideLanguage);
  if (!guideKnown) state.guideLanguage = state.language;
  populateSelect(guideLanguage, languageOptions, state.guideLanguage);

  const noticeOptions = data.notice_types.map((notice) => ({
    value: notice.id,
    label: notice.label,
  }));
  const guideType = selectById("guide-type");
  const guideTypeKnown = data.notice_types.some((notice) => notice.id === state.guideType);
  if (!guideTypeKnown && data.notice_types.length) state.guideType = data.notice_types[0].id;
  populateSelect(guideType, noticeOptions, state.guideType);

  updateAnalyzeState();
}

/**
 * @param {string} noticeType
 * @returns {string}
 */
function noticeLabel(noticeType) {
  if (!state.bootstrap) return noticeType.replace(/_/g, " ");
  const found = state.bootstrap.notice_types.find((notice) => notice.id === noticeType);
  return found ? found.label : noticeType.replace(/_/g, " ");
}

/**
 * @param {string} code
 * @returns {string}
 */
function languageName(code) {
  if (!state.bootstrap) return code;
  const found = state.bootstrap.languages.find((language) => language.code === code);
  return found ? found.native_name : code;
}


async function loadBootstrap() {
  try {
    const data = await api("/api/bootstrap?language=" + encodeURIComponent(state.language), {
      quiet: true,
    });
    applyBootstrap(data);
  } catch (error) {
    const apiError = /** @type {ApiError} */ (error);
    showInputError(
      apiError.message || "We could not load the app data.",
      apiError.hint || "Refresh the page. If the server is starting, wait a few seconds and try again."
    );
    showToast("NyayaDost could not load its language list.", "error");
  }
}

/* --------------------------------------------------------------------------
   Input handling
   -------------------------------------------------------------------------- */

/**
 * @param {"text" | "upload" | "dictate"} mode
 */
function setInputMode(mode) {
  state.inputMode = mode;
  const tabs = document.querySelectorAll("[data-input-tab]");
  tabs.forEach((tab) => {
    const element = /** @type {HTMLElement} */ (tab);
    const active = element.dataset.inputTab === mode;
    element.classList.toggle("is-active", active);
    element.setAttribute("aria-selected", String(active));
  });
  const panels = ["text", "upload", "camera", "dictate"];
  for (const panel of panels) {
    const node = byId("tab-" + panel);
    if (panel === mode) node.removeAttribute("hidden");
    else node.setAttribute("hidden", "");
  }
  if (mode !== "camera") stopCamera();
}

function updateCharCount() {
  const textarea = textareaById("notice-text");
  const count = textarea.value.length;
  const limit = state.bootstrap ? state.bootstrap.limits.max_text_chars : 50000;
  const label = count.toLocaleString("en-IN") + " " + uiText("charsUnit", "characters");
  setText("char-count", count > limit ? label + " (!)" : label);
  byId("char-count").style.color = count > limit ? "var(--danger)" : "";
}

function updateAnalyzeState() {
  const textarea = textareaById("notice-text");
  const textLength = textarea.value.trim().length;
  const limit = state.bootstrap ? state.bootstrap.limits.max_text_chars : 50000;
  const hasUsableText = textLength >= 30 && textLength <= limit;
  const hasFile = state.selectedFile !== null || state.selectedFiles.length > 0;
  inputById("analyze-button").disabled = !(hasUsableText || hasFile);
}

function bindInput() {
  const textarea = textareaById("notice-text");
  textarea.addEventListener("input", () => {
    updateCharCount();
    updateAnalyzeState();
    if (!byId("input-error").hasAttribute("hidden")) clearInputError();
  });
  textarea.addEventListener("keydown", (event) => {
    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
      event.preventDefault();
      if (!inputById("analyze-button").disabled) analyzeNotice();
    }
  });

  byId("clear-text").addEventListener("click", () => {
    textarea.value = "";
    updateCharCount();
    updateAnalyzeState();
    clearInputError();
    textarea.focus();
  });

  document.querySelectorAll("[data-input-tab]").forEach((tab) => {
    tab.addEventListener("click", () => {
      const mode = /** @type {HTMLElement} */ (tab).dataset.inputTab;
      if (mode === "text" || mode === "upload" || mode === "camera" || mode === "dictate") {
        setInputMode(mode);
      }
    });
  });

  document.querySelectorAll("[data-quick-lang]").forEach((pill) => {
    pill.addEventListener("click", () => {
      const code = /** @type {HTMLElement} */ (pill).dataset.quickLang;
      if (!code) return;
      selectById("language-select").value = code;
      changeLanguage();
    });
  });

  document.querySelectorAll("[data-sample-index]").forEach((chip) => {
    chip.addEventListener("click", () => {
      const idx = Number(/** @type {HTMLElement} */ (chip).dataset.sampleIndex || "0");
      const samples = state.bootstrap && state.bootstrap.samples ? state.bootstrap.samples : [];
      const sample = samples[idx];
      if (!sample) {
        showToast("Samples are still loading. Please try again in a moment.", "info");
        return;
      }
      clearSelectedPdf();
      setInputMode("text");
      const textarea = textareaById("notice-text");
      textarea.value = sample.text;
      updateCharCount();
      updateAnalyzeState();
      byId("workspace").scrollIntoView({ behavior: "smooth", block: "start" });
      analyzeNotice();
    });
  });

  byId("analyze-button").addEventListener("click", analyzeNotice);
  updateCharCount();
  updateAnalyzeState();
}

function bindUpload() {
  const dropzone = byId("dropzone");
  const fileInput = inputById("pdf-input");

  dropzone.addEventListener("click", () => fileInput.click());
  dropzone.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      fileInput.click();
    }
  });

  ["dragenter", "dragover"].forEach((name) => {
    dropzone.addEventListener(name, (event) => {
      event.preventDefault();
      dropzone.classList.add("is-dragging");
    });
  });
  ["dragleave", "drop"].forEach((name) => {
    dropzone.addEventListener(name, (event) => {
      event.preventDefault();
      dropzone.classList.remove("is-dragging");
    });
  });
  dropzone.addEventListener("drop", (event) => {
    const dragEvent = /** @type {DragEvent} */ (event);
    const files = dragEvent.dataTransfer && dragEvent.dataTransfer.files;
    if (files && files.length) handleFilePickerList(files);
  });

  fileInput.addEventListener("change", () => {
    if (fileInput.files && fileInput.files.length) handleFilePickerList(fileInput.files);
  });

  byId("remove-file").addEventListener("click", clearSelectedPdf);
  byId("pdf-open").addEventListener("click", (event) => {
    if (!state.pdfUrl) event.preventDefault();
  });

  document.querySelectorAll("[data-pdf-zoom]").forEach((button) => {
    button.addEventListener("click", () => {
      if (!state.pdfUrl) return;
      const zoom = /** @type {HTMLElement} */ (button).dataset.pdfZoom || "page-width";
      const frame = /** @type {HTMLIFrameElement} */ (byId("pdf-frame"));
      frame.src = state.pdfUrl + "#zoom=" + zoom + "&toolbar=1&navpanes=0";
    });
  });
}

/**
 * @param {File} file
 */
function selectPdf(file) {
  clearInputError();
  const limitMb = state.bootstrap ? state.bootstrap.limits.max_upload_mb : 10;
  const isPdf = file.type === "application/pdf" || /\.pdf$/i.test(file.name);
  const isImage = file.type.startsWith("image/");
  if (!isPdf && !isImage) {
    showInputError(
      "That file is not a PDF or a photo.",
      "Choose a PDF or a photo of the notice, or paste the notice text in the text tab."
    );
    showToast("Please choose a PDF or a photo.", "error");
    return;
  }
  if (file.size > limitMb * 1024 * 1024) {
    showInputError(
      "That file is larger than " + limitMb + " MB.",
      "Upload a smaller file, or paste only the notice text."
    );
    showToast("That file is too large.", "error");
    return;
  }

  if (state.pdfUrl) URL.revokeObjectURL(state.pdfUrl);
  state.selectedFile = file;
  state.pdfUrl = URL.createObjectURL(file);

  setText("file-name", file.name);
  setText(
    "file-size",
    formatBytes(file.size) + (isPdf ? " · PDF preview below" : " · photo preview below")
  );
  const frame = /** @type {HTMLIFrameElement} */ (byId("pdf-frame"));
  frame.title = isPdf ? "Preview of the selected PDF" : "Preview of the selected photo";
  frame.src = isPdf
    ? state.pdfUrl + "#zoom=page-width&toolbar=1&navpanes=0"
    : state.pdfUrl;
  show("pdf-frame-wrap", isPdf);
  show("vision-stage", !isPdf);
  const inspectBtn = byId("vision-inspect-btn");
  if (isImage) {
    inspectBtn.removeAttribute("hidden");
    const img = /** @type {HTMLImageElement} */ (byId("vision-preview-img"));
    img.src = state.pdfUrl;
    byId("vision-boxes").textContent = "";
    setText("vision-inspect-note", "Click “Inspect OCR Boxes” to preview Gemini Vision + Cloud Vision blocks.");
  } else {
    inspectBtn.setAttribute("hidden", "");
  }
  const zoomControls = document.querySelector(".pdf-controls");
  if (zoomControls) zoomControls.toggleAttribute("hidden", !isPdf);
  const openLink = /** @type {HTMLAnchorElement} */ (byId("pdf-open"));
  openLink.href = state.pdfUrl;
  show("file-preview", true);
  updateAnalyzeState();
  showToast(
    isPdf ? "PDF selected. Press “Decode & Simplify Notice”." : "Photo selected. Press “Decode & Simplify Notice”.",
    "success"
  );
}

function clearSelectedPdf() {
  for (const url of state.multiUrls) {
    URL.revokeObjectURL(url);
  }
  state.multiUrls = [];
  state.selectedFiles = [];
  if (state.pdfUrl) URL.revokeObjectURL(state.pdfUrl);
  state.pdfUrl = null;
  state.selectedFile = null;
  inputById("pdf-input").value = "";
  const strip = document.getElementById("multi-photo-strip");
  if (strip) {
    strip.textContent = "";
    strip.setAttribute("hidden", "");
  }
  const frame = /** @type {HTMLIFrameElement} */ (byId("pdf-frame"));
  frame.removeAttribute("src");
  const img = /** @type {HTMLImageElement} */ (byId("vision-preview-img"));
  img.removeAttribute("src");
  byId("vision-boxes").textContent = "";
  show("vision-stage", false);
  show("file-preview", false);
  updateAnalyzeState();
}

/**
 * Handle 1 PDF/image or up to 5 images for multi-page stitching.
 * @param {FileList} fileList
 */
function handleFilePickerList(fileList) {
  const list = Array.from(fileList);
  if (list.length === 1) {
    selectPdf(list[0]);
    return;
  }
  clearInputError();
  if (list.length > 5) {
    showInputError(
      "Please select at most 5 notice pages at a time.",
      "Pick up to 5 photos of the notice pages or combine them into a single PDF."
    );
    showToast("Maximum 5 pages supported.", "error");
    return;
  }
  const limitMb = state.bootstrap ? state.bootstrap.limits.max_upload_mb : 10;
  for (let i = 0; i < list.length; i += 1) {
    const f = list[i];
    if (!f.type.startsWith("image/")) {
      showInputError(
        "Multi-file upload supports photos only (JPG, PNG, WEBP).",
        "Upload 1 PDF at a time, or select 1–5 photos."
      );
      showToast("Only photos can be stitched together.", "error");
      return;
    }
    if (f.size > limitMb * 1024 * 1024) {
      showInputError(
        "Page " + (i + 1) + " is larger than " + limitMb + " MB.",
        "Upload smaller photos or fewer pages."
      );
      showToast("One selected photo is too large.", "error");
      return;
    }
  }

  for (const url of state.multiUrls) URL.revokeObjectURL(url);
  if (state.pdfUrl) URL.revokeObjectURL(state.pdfUrl);
  state.pdfUrl = null;
  state.selectedFile = null;
  state.selectedFiles = list;
  state.multiUrls = list.map((f) => URL.createObjectURL(f));

  const totalBytes = list.reduce((acc, f) => acc + f.size, 0);
  setText("file-name", list.length + " notice pages ready to stitch");
  setText("file-size", formatBytes(totalBytes) + " total");

  const strip = document.getElementById("multi-photo-strip");
  if (strip) {
    strip.textContent = "";
    list.forEach((f, idx) => {
      const card = el("div", "multi-photo-thumb");
      const thumbImg = document.createElement("img");
      thumbImg.src = state.multiUrls[idx];
      thumbImg.alt = "Notice page " + (idx + 1);
      const caption = el("span", "");
      caption.textContent = "Page " + (idx + 1);
      card.appendChild(thumbImg);
      card.appendChild(caption);
      strip.appendChild(card);
    });
    strip.removeAttribute("hidden");
  }

  show("pdf-frame-wrap", false);
  show("vision-stage", false);
  byId("vision-inspect-btn").setAttribute("hidden", "");
  const zoomControls = document.querySelector(".pdf-controls");
  if (zoomControls) zoomControls.setAttribute("hidden", "");
  show("file-preview", true);
  updateAnalyzeState();
  showToast(list.length + " pages ready. Press EXPLAIN THIS NOTICE.", "success");
}

/**
 * @param {number} bytes
 * @returns {string}
 */
function formatBytes(bytes) {
  if (bytes < 1024) return bytes + " B";
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(0) + " KB";
  return (bytes / (1024 * 1024)).toFixed(1) + " MB";
}

/* --------------------------------------------------------------------------
   Dictation
   -------------------------------------------------------------------------- */

function bindDictation() {
  const recordButton = byId("record-button");
  recordButton.addEventListener("click", () => {
    if (state.recording.recorder && state.recording.recorder.state === "recording") {
      stopRecording();
    } else {
      startRecording();
    }
  });

  byId("record-stop").addEventListener("click", stopRecording);
  byId("record-discard").addEventListener("click", discardRecording);
  byId("use-transcript").addEventListener("click", transcribeRecording);

  inputById("audio-input").addEventListener("change", () => {
    const input = inputById("audio-input");
    const file = input.files && input.files[0];
    if (!file) return;
    if (file.size > 10 * 1024 * 1024) {
      showInputError("That recording is larger than 10 MB.", "Record a shorter message, or upload a smaller audio file.");
      return;
    }
    state.recording.blob = file;
    const playback = /** @type {HTMLAudioElement} */ (byId("record-playback"));
    playback.src = URL.createObjectURL(file);
    playback.removeAttribute("hidden");
    show("use-transcript", true);
    clearInputError();
    showToast("Audio ready. Transcribe it when you are ready.", "success");
  });
}

async function startRecording() {
  clearInputError();
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || typeof MediaRecorder === "undefined") {
    showInputError(
      "Your browser cannot record audio here.",
      "Use Chrome, Edge, Firefox, or Safari over HTTPS (or localhost), or upload an audio file below."
    );
    return;
  }

  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const mime = pickRecordingMime();
    const recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
    state.recording.stream = stream;
    state.recording.recorder = recorder;
    state.recording.chunks = [];
    state.recording.startedAt = Date.now();

    recorder.addEventListener("dataavailable", (event) => {
      if (event.data && event.data.size > 0) state.recording.chunks.push(event.data);
    });
    recorder.addEventListener("stop", () => {
      const blob = new Blob(state.recording.chunks, { type: recorder.mimeType || "audio/webm" });
      state.recording.blob = blob;
      const playback = /** @type {HTMLAudioElement} */ (byId("record-playback"));
      if (playback.src) URL.revokeObjectURL(playback.src);
      playback.src = URL.createObjectURL(blob);
      playback.removeAttribute("hidden");
      show("use-transcript", true);
      show("record-actions", false);
      stopStream();
      state.recording.recorder = null;
    });

    recorder.start();
    byId("record-button").setAttribute("aria-pressed", "true");
    setText("record-label", "Stop recording");
    setText("record-hint", "Recording… speak clearly and include the date, sender, and amount.");
    show("record-actions", true);
    show("use-transcript", false);
    byId("record-timer").removeAttribute("hidden");
    state.recording.timer = window.setInterval(updateRecordingTimer, 250);
    updateRecordingTimer();
  } catch (error) {
    const message =
      error && (error.name === "NotAllowedError" || error.name === "SecurityError")
        ? "Microphone permission was not granted."
        : "We could not start the microphone.";
    showInputError(
      message,
      "Allow microphone access in your browser settings, or upload an audio file instead."
    );
    showToast(message, "error");
  }
}

function pickRecordingMime() {
  if (typeof MediaRecorder === "undefined" || typeof MediaRecorder.isTypeSupported !== "function") return "";
  const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
  for (const candidate of candidates) {
    if (MediaRecorder.isTypeSupported(candidate)) return candidate;
  }
  return "";
}

function stopRecording() {
  const recorder = state.recording.recorder;
  if (recorder && recorder.state !== "inactive") recorder.stop();
  if (state.recording.timer !== null) {
    window.clearInterval(state.recording.timer);
    state.recording.timer = null;
  }
  byId("record-button").setAttribute("aria-pressed", "false");
  setText("record-label", "Start recording");
  setText("record-hint", "Recording stopped. Play it back, or transcribe it with Gemini Transcribe.");
}

function discardRecording() {
  stopRecording();
  stopStream();
  state.recording.blob = null;
  state.recording.chunks = [];
  const playback = /** @type {HTMLAudioElement} */ (byId("record-playback"));
  playback.pause();
  if (playback.src) URL.revokeObjectURL(playback.src);
  playback.removeAttribute("src");
  playback.setAttribute("hidden", "");
  show("use-transcript", false);
  show("record-actions", false);
  byId("record-timer").textContent = "00:00";
  setText("record-hint", "Speak the notice aloud. Your browser may ask for microphone permission.");
}

function stopStream() {
  if (state.recording.stream) {
    state.recording.stream.getTracks().forEach((track) => track.stop());
    state.recording.stream = null;
  }
}

function updateRecordingTimer() {
  const elapsed = Math.max(0, Math.floor((Date.now() - state.recording.startedAt) / 1000));
  const minutes = String(Math.floor(elapsed / 60)).padStart(2, "0");
  const seconds = String(elapsed % 60).padStart(2, "0");
  byId("record-timer").textContent = minutes + ":" + seconds;
}

async function transcribeRecording() {
  const blob = state.recording.blob;
  if (!blob) {
    showInputError("There is no recording to transcribe.", "Record a message first, or upload an audio file.");
    return;
  }
  const button = byId("use-transcript");
  button.setAttribute("disabled", "");
  const originalLabel = button.textContent || "Use this transcript";
  button.textContent = "Transcribing…";
  clearInputError();
  try {
    const form = new FormData();
    form.append("file", blob, "dictation.webm");
    form.append("language", state.language);
    const data = await api("/api/stt", { method: "POST", body: form, timeout: 60000 });
    const textarea = textareaById("notice-text");
    textarea.value = data.transcript || "";
    updateCharCount();
    updateAnalyzeState();
    setInputMode("text");
    textarea.focus();
    if (data.warning) {
      showInputError(data.warning, "You can edit the transcript before analysing it.", "info");
    } else {
      showToast("Transcript ready. Check it before analysing.", "success");
    }
  } catch (error) {
    const apiError = /** @type {ApiError} */ (error);
    showInputError(apiError.message, apiError.hint);
    showToast(apiError.message, "error");
  } finally {
    button.removeAttribute("disabled");
    button.textContent = originalLabel;
  }
}

/* --------------------------------------------------------------------------
   Analysis
   -------------------------------------------------------------------------- */

function setStage(name, status) {
  const item = document.querySelector('#processing-stages li[data-stage="' + name + '"]');
  if (!item) return;
  item.classList.remove("is-active", "is-done");
  if (status === "active") item.classList.add("is-active");
  if (status === "done") item.classList.add("is-done");
}

function startProcessing() {
  clearInputError();
  show("processing", true);
  show("empty-state", false);
  show("result-root", false);
  setText("result-panel-note", "Reading the notice");
  const stages = ["parse", "distil", "translate"];
  stages.forEach((stage) => setStage(stage, ""));
  setStage("parse", "active");
  let index = 0;
  if (stageTimer !== null) window.clearInterval(stageTimer);
  stageTimer = window.setInterval(() => {
    if (index < stages.length - 1) {
      setStage(stages[index], "done");
      index += 1;
      setStage(stages[index], "active");
    }
  }, 700);
}

async function finishProcessing() {
  if (stageTimer !== null) {
    window.clearInterval(stageTimer);
    stageTimer = null;
  }
  ["parse", "distil", "translate"].forEach((stage) => setStage(stage, "done"));
  await delay(280);
}

function stopProcessing() {
  if (stageTimer !== null) {
    window.clearInterval(stageTimer);
    stageTimer = null;
  }
  show("processing", false);
}

/**
 * @param {() => Promise<any>} requestFactory
 */
async function performAnalysis(requestFactory) {
  const hadResult = Boolean(state.analysis);
  startProcessing();
  const started = Date.now();
  try {
    const data = await requestFactory();
    const remaining = Math.max(0, 1400 - (Date.now() - started));
    if (remaining) await delay(remaining);
    await finishProcessing();
    state.analysis = data;
    renderAnalysis(data);
    stopProcessing();
    show("empty-state", false);
    show("result-root", true);
    setText("result-panel-note", uiText("explainedJustNow", "Explained just now"));
    document.title = data.notice_type_label + " — BRIEFCASE";
    if (window.innerWidth < 980) {
      byId("result-root").scrollIntoView({ behavior: "smooth", block: "start" });
    }
  } catch (error) {
    stopProcessing();
    if (hadResult) show("result-root", true);
    else show("empty-state", true);
    setText(
      "result-panel-note",
      hadResult ? uiText("keptPrevNote", "Previous result kept") : uiText("waitingNote", "Waiting for a notice")
    );
    const apiError = /** @type {ApiError} */ (error);
    showInputError(apiError.message, apiError.hint);
    showToast(apiError.message, "error");
  }
}

async function analyzeNotice() {
  const textarea = textareaById("notice-text");
  const text = textarea.value.trim();
  const limit = state.bootstrap ? state.bootstrap.limits.max_text_chars : 50000;

  if (state.selectedFiles.length > 1) {
    const form = new FormData();
    state.selectedFiles.forEach((file) => {
      form.append("files", file, file.name);
    });
    form.append("language", state.language);
    await performAnalysis(() => api("/api/analyze/multi-upload", { method: "POST", body: form, timeout: 60000 }));
    return;
  }

  if (state.selectedFile) {
    const form = new FormData();
    form.append("file", state.selectedFile, state.selectedFile.name);
    form.append("language", state.language);
    await performAnalysis(() => api("/api/analyze/upload", { method: "POST", body: form, timeout: 45000 }));
    return;
  }

  if (text.length < 30) {
    showInputError(
      "Please add at least a few lines of the notice.",
      "Paste the text or upload a PDF or photo. Thirty characters is the minimum."
    );
    showToast("Add the notice text first.", "error");
    return;
  }
  if (text.length > limit) {
    showInputError(
      "This notice is longer than the " + limit.toLocaleString("en-IN") + " character limit.",
      "Paste only the notice pages that contain the demand and the deadline."
    );
    return;
  }

  await performAnalysis(() =>
    api("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, language: state.language, source_name: "Pasted notice" }),
      timeout: 45000,
    })
  );
}

/* --------------------------------------------------------------------------
   Result rendering
   -------------------------------------------------------------------------- */

/**
 * @param {any} data
 */
function renderAnalysis(data) {
  const labels = data.labels || {};
  setText("result-kicker", (data.notice_type_label || data.notice_type_label_en) + " · " + displayDate(data.generated_at));
  setText("result-type", data.notice_type_label);
  setText("result-statute", data.statute || "");
  setText("confidence-value", Math.round(data.confidence * 100) + "%");
  byId("confidence-ring").style.setProperty("--confidence", String(Math.round(data.confidence * 100)));

  const badgeRow = byId("badge-row");
  badgeRow.textContent = "";
  const modeLabels = {
    live: uiText("modeLive", "Gemini live"),
    hybrid: uiText("modeHybrid", "Gemini Vision + rulebook"),
    offline: uiText("modeOfflineRulebook", "Offline rulebook"),
  };
  badgeRow.appendChild(makeBadge(modeLabels[data.mode] || uiText("modeOfflineRulebook", "Offline rulebook"), data.mode === "offline" ? "is-offline" : "is-live"));
  badgeRow.appendChild(makeBadge(languageName(data.language), ""));
  if (data.degraded) badgeRow.appendChild(makeBadge(uiText("modeFallback", "Fallback used"), "is-warning"));
  if (data.source && data.source.kind === "pdf") badgeRow.appendChild(makeBadge(uiText("badgePdf", "PDF"), ""));
  if (data.source && data.source.kind === "image") badgeRow.appendChild(makeBadge(uiText("badgePhoto", "Photo"), ""));

  const warning = byId("result-warning");
  if (data.warning) {
    warning.textContent = data.warning;
    warning.removeAttribute("hidden");
  } else {
    warning.textContent = "";
    warning.setAttribute("hidden", "");
  }

  setText("summary-label", labels.summary || "What This Notice Means");
  setText("deadline-label", labels.deadlines || "Critical Deadlines");
  setText("steps-label", labels.steps || "Immediate Next Steps");
  setText("audio-label", labels.audio || "Listen to this explanation");
  setText("original-label", labels.original || "Original Legalese");
  setText("glossary-label", labels.glossary || "Legal Terms, Decoded");
  setText("reply-label", labels.reply || "Reply Draft");
  setText("summary-title", data.notice_type_label || "Summary");
  setText("summary-body", data.summary_body || "");
  setText("written-only-title", data.notice_type_label || "Written Explanation");
  setText("written-only-body", data.summary_body || "");
  applyExplanationTypography(data.summary_body || "", data.language || state.language);
  setText("original-text", data.original_text || "");
  setText("result-disclaimer", data.disclaimer || "");

  renderFacts(data.facts || []);
  renderDeadlines(data.deadlines || [], labels);
  renderSavedReminders();
  runScamCheck(data.original_text || data.summary_body || "", data.language || state.language);
  const shareStatus = document.getElementById("caregiver-share-status");
  if (shareStatus) {
    shareStatus.textContent = "";
    shareStatus.setAttribute("hidden", "");
  }
  if (guidedState.enabled) {
    setGuidedStep(3);
  }
  renderHighlightedNotice(data.original_text || "", "all");
  loadPersonalizedGuide(true);
  renderSteps(data.steps || [], data.analysis_id, labels);
  renderGlossary(data.glossary || []);
  renderReply(data.reply || {}, labels);
  resetAudio(data);
  resetTranslation();

  setText("audio-title", uiText("audioTitlePrefix", "Listen in") + " " + languageName(data.language));
  setText("audio-note", uiText("audioNoteDefault", "Tap Listen to hear this explanation spoken clearly in your language."));
  byId("audio-load").textContent = uiText("loadAudioBtn", "Listen (Gemini Voice)");
  byId("audio-load").removeAttribute("disabled");

  switchResultTab("breakdown");
}

/**
 * @param {string} text
 * @param {string} className
 * @returns {HTMLElement}
 */
function makeBadge(text, className) {
  const badge = el("span", "badge " + className, text);
  return badge;
}

/**
 * @param {string} iso
 * @returns {string}
 */
function displayDate(iso) {
  if (!iso) return "";
  const value = new Date(iso);
  if (Number.isNaN(value.getTime())) return "";
  return value.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
}

/**
 * @param {Array<{ label: string, value: string }>} facts
 */
function renderFacts(facts) {
  const strip = byId("facts-strip");
  strip.textContent = "";
  for (const fact of facts) {
    const item = el("div", "fact-item");
    item.appendChild(el("span", "fact-label", fact.label));
    item.appendChild(el("span", "fact-value", fact.value));
    strip.appendChild(item);
  }
  if (!facts.length) {
    const item = el("div", "fact-item");
    item.appendChild(el("span", "fact-label", "Key facts"));
    item.appendChild(el("span", "fact-value", "Read the notice text for the full facts."));
    strip.appendChild(item);
  }
}

/**
 * @param {Array<any>} deadlines
 * @param {Record<string, string>} labels
 */
function renderDeadlines(deadlines, labels) {
  const grid = byId("deadline-grid");
  grid.textContent = "";
  for (const deadline of deadlines) {
    const severity = ["critical", "warning", "normal"].includes(deadline.severity) ? deadline.severity : "warning";
    const card = el("article", "deadline-card severity-" + severity);
    const top = el("div", "deadline-top");
    const label = el("p", "deadline-label", deadline.label || "Response deadline");
    const days = el("div", "deadline-days");
    const remaining = Number(deadline.days_remaining);
    const overdue = remaining < 0;
    const number = el("strong", "", String(Math.abs(remaining)));
    const unit = el(
      "small",
      "",
      overdue
        ? labels.overdue || "Deadline has passed"
        : remaining === 0
          ? labels.due_today || "Due today"
          : formatTemplate(labels.days_left || "{days} days left", { days: remaining })
    );
    days.appendChild(number);
    days.appendChild(unit);
    top.appendChild(label);
    top.appendChild(days);
    card.appendChild(top);
    card.appendChild(el("p", "deadline-date", deadline.date_display || deadline.date));
    card.appendChild(el("span", "deadline-source", deadline.source_label || ""));
    if (deadline.note) card.appendChild(el("p", "deadline-note", deadline.note));
    if (deadline.date && /^\d{4}-\d{2}-\d{2}$/.test(deadline.date)) {
      const calRow = el("div", "deadline-cal-actions");
      const noticeTitle = (state.analysis ? state.analysis.notice_type_label_en : "Legal Notice") + " — " + (deadline.label || "Deadline");
      const compact = deadline.date.replace(/-/g, "");
      const gcal = /** @type {HTMLAnchorElement} */ (el("a", "button tiny", "+ Google Calendar"));
      gcal.href =
        "https://calendar.google.com/calendar/render?action=TEMPLATE" +
        "&text=" + encodeURIComponent(noticeTitle) +
        "&dates=" + compact + "/" + compact +
        "&details=" + encodeURIComponent((deadline.note || "Notice response deadline") + " · Free legal aid helpline: 15100");
      gcal.target = "_blank";
      gcal.rel = "noopener";
      const ics = /** @type {HTMLAnchorElement} */ (el("a", "button tiny", "Download .ics"));
      ics.href =
        "/api/calendar/ics?title=" + encodeURIComponent(noticeTitle) +
        "&date_iso=" + encodeURIComponent(deadline.date) +
        "&details=" + encodeURIComponent(deadline.note || "Notice response deadline");
      ics.setAttribute("download", "");
      calRow.appendChild(gcal);
      calRow.appendChild(ics);
      card.appendChild(calRow);
    }
    grid.appendChild(card);
  }
  if (!deadlines.length) {
    grid.appendChild(el("p", "field-hint", "No deadline could be read from this notice. Treat 15 days from receipt as a working date and confirm with an advocate."));
  }
}

/**
 * @param {Array<any>} steps
 * @param {string} analysisId
 * @param {Record<string, string>} labels
 */
function renderSteps(steps, analysisId, labels) {
  const list = byId("steps-list");
  list.textContent = "";
  const storageKey = STORAGE.checksPrefix + analysisId;
  let checked = [];
  try {
    const raw = window.localStorage.getItem(storageKey);
    checked = raw ? JSON.parse(raw) : [];
  } catch (error) {
    checked = [];
  }
  if (!Array.isArray(checked)) checked = [];

  const ordered = steps.slice().sort((a, b) => Number(a.priority) - Number(b.priority));
  for (const step of ordered) {
    const item = el("li", "step-item");
    const checkbox = /** @type {HTMLInputElement} */ (document.createElement("input"));
    checkbox.type = "checkbox";
    checkbox.className = "step-check";
    checkbox.id = "step-" + step.id;
    checkbox.setAttribute("aria-label", step.title);
    checkbox.checked = checked.includes(step.id);
    item.classList.toggle("is-done", checkbox.checked);

    const body = el("div", "step-body");
    const titleLine = el("div", "step-title");
    titleLine.appendChild(el("span", "step-number", String(step.priority).padStart(2, "0")));
    titleLine.appendChild(document.createTextNode(step.title));
    body.appendChild(titleLine);
    if (step.detail) body.appendChild(el("p", "step-detail", step.detail));

    checkbox.addEventListener("change", () => {
      item.classList.toggle("is-done", checkbox.checked);
      const current = new Set(readChecked(storageKey));
      if (checkbox.checked) current.add(step.id);
      else current.delete(step.id);
      try {
        window.localStorage.setItem(storageKey, JSON.stringify(Array.from(current)));
      } catch (error) {
        /* Storage is a convenience, not a requirement. */
      }
      updateStepProgress();
    });

    item.appendChild(checkbox);
    item.appendChild(body);
    list.appendChild(item);
  }

  setText("steps-progress-label", formatTemplate(labels.checklist_progress || "{done} of {total} steps completed", {
    done: 0,
    total: ordered.length,
  }));
  updateStepProgress();
}

/**
 * @param {string} storageKey
 * @returns {string[]}
 */
function readChecked(storageKey) {
  try {
    const raw = window.localStorage.getItem(storageKey);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed.map(String) : [];
  } catch (error) {
    return [];
  }
}

function updateStepProgress() {
  const list = byId("steps-list");
  const checks = list.querySelectorAll(".step-check");
  const total = checks.length;
  let done = 0;
  checks.forEach((check) => {
    if (/** @type {HTMLInputElement} */ (check).checked) done += 1;
  });
  const ratio = total ? (done / total) * 100 : 0;
  const bar = byId("steps-progress-bar");
  bar.style.width = ratio + "%";
  const labelTemplate =
    state.analysis && state.analysis.labels && state.analysis.labels.checklist_progress
      ? state.analysis.labels.checklist_progress
      : "{done} of {total} steps completed";
  setText("steps-progress-label", formatTemplate(labelTemplate, { done, total }));
}

/**
 * @param {Array<{ term: string, meaning: string }>} glossary
 */
function renderGlossary(glossary) {
  const list = byId("glossary-list");
  list.textContent = "";
  for (const item of glossary) {
    const row = el("div", "glossary-item");
    row.appendChild(el("dt", "glossary-term", item.term));
    row.appendChild(el("dd", "glossary-meaning", item.meaning));
    list.appendChild(row);
  }
  if (!glossary.length) {
    const row = el("div", "glossary-item");
    row.appendChild(el("dt", "glossary-term", "No glossary terms"));
    row.appendChild(el("dd", "glossary-meaning", "This notice did not contain a term from the curated glossary."));
    list.appendChild(row);
  }
}

/**
 * @param {{ subject?: string, note?: string, template?: string }} reply
 * @param {Record<string, string>} labels
 */
function renderReply(reply, labels) {
  setText("reply-subject", reply.subject || labels.reply || "Reply to the notice");
  setText("reply-note", reply.note || labels.reply_note || "");
  setText("reply-template", reply.template || "");
}

/* --------------------------------------------------------------------------
   Result tabs, copy, share, print
   -------------------------------------------------------------------------- */

/**
 * @param {string} tab
 */
function switchResultTab(tab) {
  const tabs = document.querySelectorAll("[data-result-tab]");
  tabs.forEach((button) => {
    const element = /** @type {HTMLElement} */ (button);
    const active = element.dataset.resultTab === tab;
    element.classList.toggle("is-active", active);
    element.setAttribute("aria-selected", String(active));
  });
  const panels = ["breakdown", "written", "ask", "reply", "original", "glossary"];
  for (const panel of panels) {
    if (panel === tab) byId("tab-" + panel).removeAttribute("hidden");
    else byId("tab-" + panel).setAttribute("hidden", "");
  }
}

function bindResultTabs() {
  document.querySelectorAll("[data-result-tab]").forEach((button) => {
    button.addEventListener("click", () => {
      const tab = /** @type {HTMLElement} */ (button).dataset.resultTab;
      if (tab) switchResultTab(tab);
    });
  });
}

/**
 * @param {string} text
 * @returns {Promise<void>}
 */
async function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const area = document.createElement("textarea");
  area.value = text;
  area.setAttribute("readonly", "");
  area.style.position = "fixed";
  area.style.opacity = "0";
  document.body.appendChild(area);
  area.select();
  const copied = document.execCommand("copy");
  document.body.removeChild(area);
  if (!copied) throw new Error("Copy failed");
}

function bindResultActions() {
  byId("copy-summary").addEventListener("click", async () => {
    if (!state.analysis) return;
    try {
      await copyText(state.analysis.summary_title + "\n\n" + state.analysis.summary_body);
      showToast("Summary copied to the clipboard.", "success");
    } catch (error) {
      showToast("Copy did not work in this browser. Select the text and copy it manually.", "error");
    }
  });

  byId("copy-reply").addEventListener("click", async () => {
    if (!state.analysis) return;
    try {
      await copyText(state.analysis.reply.template || "");
      showToast("Reply draft copied. Fill in the blanks before sending.", "success");
    } catch (error) {
      showToast("Copy did not work in this browser. Select the draft and copy it manually.", "error");
    }
  });

  byId("print-button").addEventListener("click", () => window.print());
  byId("print-reply").addEventListener("click", () => window.print());

  byId("share-button").addEventListener("click", async () => {
    if (!state.analysis) return;
    const text = buildShareText(state.analysis);
    if (navigator.share) {
      try {
        await navigator.share({ title: state.analysis.notice_type_label, text });
        return;
      } catch (error) {
        if (error && error.name === "AbortError") return;
      }
    }
    try {
      await copyText(text);
      showToast("Checklist copied. Paste it into WhatsApp or email.", "success");
    } catch (error) {
      showToast("Sharing is not available in this browser.", "error");
    }
  });

  const summaryFsBtn = document.getElementById("summary-fullscreen-btn");
  if (summaryFsBtn) {
    summaryFsBtn.addEventListener("click", () => {
      switchResultTab("written");
      setWrittenFullscreen(true);
    });
  }

  const writtenFsBtn = document.getElementById("written-fullscreen-btn");
  if (writtenFsBtn) {
    writtenFsBtn.addEventListener("click", () => setWrittenFullscreen(true));
  }
  const writtenExitBtn = document.getElementById("written-exit-fullscreen");
  if (writtenExitBtn) {
    writtenExitBtn.addEventListener("click", () => setWrittenFullscreen(false));
  }
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") setWrittenFullscreen(false);
  });

  byId("device-voice").addEventListener("click", () => {
    if (!state.analysis) return;
    if (state.speaking && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
      state.speaking = false;
      return;
    }
    const steps = state.analysis.steps.slice(0, 4).map((step) => step.title).join(". ");
    speakText(
      state.analysis.summary_title + ". " + state.analysis.summary_body + ". " + steps,
      state.analysis.language
    );
  });

  byId("translate-button").addEventListener("click", translateOriginal);
}

/**
 * @param {any} data
 * @returns {string}
 */
function buildShareText(data) {
  const deadlines = data.deadlines
    .map((deadline) => "• " + deadline.label + " — " + deadline.date_display + " (" + deadline.source_label + ")")
    .join("\n");
  const steps = data.steps
    .slice()
    .sort((a, b) => a.priority - b.priority)
    .map((step, index) => (index + 1) + ". " + step.title)
    .join("\n");
  return (
    data.notice_type_label +
    "\n\n" +
    data.summary_body +
    "\n\n" +
    (data.labels.deadlines || "Critical Deadlines") +
    ":\n" +
    (deadlines || "No deadline found.") +
    "\n\n" +
    (data.labels.steps || "Immediate Next Steps") +
    ":\n" +
    steps +
    "\n\n" +
    data.disclaimer +
    "\n\nShared from BRIEFCASE"
  );
}

/**
 * @param {string} text
 * @param {string} language
 */
function speakText(text, language) {
  if (!("speechSynthesis" in window)) {
    showToast("Your browser does not support the device voice. Load the Gemini audio instead.", "error");
    return;
  }
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = TTS_LANG[language] || "en-IN";
  utterance.rate = 0.95;
  utterance.pitch = 1;
  const voices = window.speechSynthesis.getVoices();
  const match =
    voices.find((voice) => voice.lang === utterance.lang) ||
    voices.find((voice) => voice.lang && voice.lang.split("-")[0] === language);
  if (match) utterance.voice = match;
  utterance.addEventListener("start", () => {
    state.speaking = true;
    const btn = document.getElementById("device-voice");
    if (btn) btn.textContent = "◼ Stop device voice";
  });
  utterance.addEventListener("end", () => {
    state.speaking = false;
    const btn = document.getElementById("device-voice");
    if (btn) btn.textContent = "Use phone/computer voice";
  });
  utterance.addEventListener("error", () => {
    state.speaking = false;
    const btn = document.getElementById("device-voice");
    if (btn) btn.textContent = "Use phone/computer voice";
    showToast("The device voice could not read this text.", "error");
  });
  window.speechSynthesis.speak(utterance);
}

/**
 * Adjust summary & written explanation font size and line-height by language script & length.
 * @param {string} text
 * @param {string} language
 */
function applyExplanationTypography(text, language) {
  const len = (text || "").length;
  const isIndic = ["mr", "hi", "gu", "ta", "te", "bn"].includes(language);
  let sizeRem = 1.18;
  if (len <= 220) sizeRem = 1.42;
  else if (len <= 480) sizeRem = 1.28;
  else sizeRem = 1.14;

  if (isIndic) sizeRem += 0.1;
  const lineHeight = isIndic ? "1.88" : "1.72";

  for (const id of ["summary-body", "written-only-body"]) {
    const node = document.getElementById(id);
    if (node) {
      node.style.fontSize = sizeRem.toFixed(2) + "rem";
      node.style.lineHeight = lineHeight;
    }
  }
}

/**
 * Toggle full-screen reading overlay for the Written Explanation card.
 * @param {boolean} enabled
 */
function setWrittenFullscreen(enabled) {
  const card = document.getElementById("written-reader-card");
  const enterBtn = document.getElementById("written-fullscreen-btn");
  const exitBtn = document.getElementById("written-exit-fullscreen");
  const details = /** @type {HTMLDetailsElement | null} */ (document.getElementById("written-collapsible"));
  if (!card) return;
  card.classList.toggle("is-fullscreen", enabled);
  document.body.classList.toggle("has-fullscreen-reader", enabled);
  if (enabled && details) details.open = true;
  if (enterBtn) enterBtn.toggleAttribute("hidden", enabled);
  if (exitBtn) exitBtn.toggleAttribute("hidden", !enabled);
}

/* --------------------------------------------------------------------------
   Translation
   -------------------------------------------------------------------------- */

function resetTranslation() {
  show("translated-text", false);
  show("translation-warning", false);
  byId("translation-warning").textContent = "";
  byId("translate-button").removeAttribute("disabled");
  byId("translate-button").textContent = uiText("translateOrigBtn", "Translate the original");
}

async function translateOriginal() {
  if (!state.analysis) return;
  const button = byId("translate-button");
  button.setAttribute("disabled", "");
  button.textContent = uiText("translatingBtn", "Translating…");
  show("translation-warning", false);
  show("translated-text", false);
  try {
    const data = await api("/api/translate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: state.analysis.original_text,
        target_language: state.language,
        source_language: "auto",
      }),
      timeout: 45000,
    });
    const warning = byId("translation-warning");
    if (data.warning) {
      warning.textContent = data.warning;
      warning.className = "inline-alert is-info";
      warning.removeAttribute("hidden");
    }
    const output = byId("translated-text");
    output.textContent = data.translated_text || "";
    output.removeAttribute("hidden");
    if (!data.warning) showToast("Translation ready.", "success");
  } catch (error) {
    const apiError = /** @type {ApiError} */ (error);
    const warning = byId("translation-warning");
    warning.textContent = apiError.message + (apiError.hint ? " " + apiError.hint : "");
    warning.className = "inline-alert";
    warning.removeAttribute("hidden");
    showToast(apiError.message, "error");
  } finally {
    button.removeAttribute("disabled");
    button.textContent = uiText("translateOrigBtn", "Translate the original");
  }
}

/* --------------------------------------------------------------------------
   Audio player
   -------------------------------------------------------------------------- */

function resetAudio(data) {
  cleanupAudio();
  setText("audio-note", uiText("audioNoteDefault", "Tap Listen to hear this explanation spoken clearly in your language."));
  if (data) setText("audio-title", uiText("audioTitlePrefix", "Listen in") + " " + languageName(data.language));
}

function cleanupAudio() {
  if (state.audio.element) {
    state.audio.element.pause();
    state.audio.element.removeAttribute("src");
    state.audio.element.load();
  }
  if (state.audio.url) URL.revokeObjectURL(state.audio.url);
  state.audio = { element: null, url: null, analysisId: null, peaks: [] };
  show("audio-player", false);
  show("audio-controls", false);
  byId("wave-progress").style.width = "0%";
  setText("audio-time", "0:00 / 0:00");
  setText("audio-play", "▶");
  byId("audio-play").setAttribute("aria-label", "Play audio");
}

function bindAudio() {
  byId("audio-load").addEventListener("click", loadAudio);
  byId("audio-play").addEventListener("click", toggleAudioPlayback);
  byId("waveform").addEventListener("pointerdown", beginScrub);
  byId("waveform").addEventListener("pointermove", moveScrub);
  byId("waveform").addEventListener("pointerup", endScrub);
  byId("waveform").addEventListener("pointercancel", endScrub);

  document.querySelectorAll("[data-speed]").forEach((button) => {
    button.addEventListener("click", () => {
      const speed = Number(/** @type {HTMLElement} */ (button).dataset.speed || "1");
      if (state.audio.element) state.audio.element.playbackRate = speed;
      document.querySelectorAll("[data-speed]").forEach((other) => {
        other.classList.toggle("is-active", other === button);
      });
    });
  });
}

let scrubbing = false;

/**
 * @param {PointerEvent} event
 */
function beginScrub(event) {
  if (!state.audio.element) return;
  scrubbing = true;
  /** @type {HTMLElement} */ (event.currentTarget).setPointerCapture(event.pointerId);
  seekFromPointer(event);
}

/**
 * @param {PointerEvent} event
 */
function moveScrub(event) {
  if (!scrubbing) return;
  seekFromPointer(event);
}

function endScrub() {
  scrubbing = false;
}

/**
 * @param {PointerEvent} event
 */
function seekFromPointer(event) {
  const audio = state.audio.element;
  if (!audio || !Number.isFinite(audio.duration) || audio.duration <= 0) return;
  const target = /** @type {HTMLElement} */ (event.currentTarget);
  const rect = target.getBoundingClientRect();
  const ratio = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
  audio.currentTime = ratio * audio.duration;
  updateAudioProgress();
}

async function loadAudio() {
  if (!state.analysis) return;
  if (state.audio.element && state.audio.analysisId === state.analysis.analysis_id) {
    toggleAudioPlayback();
    return;
  }
  const button = byId("audio-load");
  button.setAttribute("disabled", "");
  button.textContent = "Preparing…";
  setText("audio-note", "Gemini is preparing the spoken explanation…");
  try {
    const voiceSelect = document.getElementById("tts-voice-select");
    const speaker = voiceSelect ? /** @type {HTMLSelectElement} */ (voiceSelect).value : "Kore";
    const data = await api("/api/tts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: state.analysis.tts_text, language: state.language, speaker, pace: 1 }),
      timeout: 60000,
    });
    setupAudio(data);
    button.textContent = "Reload audio";
  } catch (error) {
    const apiError = /** @type {ApiError} */ (error);
    setText("audio-note", apiError.message + (apiError.hint ? " " + apiError.hint : ""));
    showToast(apiError.message, "error");
    button.textContent = "Load audio";
  } finally {
    button.removeAttribute("disabled");
  }
}

/**
 * @param {any} data
 */
function setupAudio(data) {
  cleanupAudio();
  let binary;
  try {
    binary = window.atob(data.audio_base64 || "");
  } catch (error) {
    setText("audio-note", "The audio data could not be decoded. Try loading it again.");
    showToast("The audio could not be decoded.", "error");
    return;
  }
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
  const blob = new Blob([bytes], { type: data.mime_type || "audio/wav" });
  const url = URL.createObjectURL(blob);
  const audio = new Audio(url);
  audio.preload = "auto";
  state.audio.element = audio;
  state.audio.url = url;
  state.audio.analysisId = state.analysis ? state.analysis.analysis_id : null;
  state.audio.peaks = pseudoWaveform(data.transcript || "nyayadost");

  show("audio-player", true);
  show("audio-controls", true);
  drawWaveform(state.audio.peaks);

  audio.addEventListener("timeupdate", updateAudioProgress);
  audio.addEventListener("loadedmetadata", updateAudioProgress);
  audio.addEventListener("ended", () => {
    setText("audio-play", "▶");
    byId("audio-play").setAttribute("aria-label", "Play audio");
  });
  audio.addEventListener("error", () => {
    setText("audio-note", "The audio could not be played. Try loading it again, or use the device voice.");
  });

  const warning = data.warning || "";
  setText(
    "audio-note",
    warning ||
      (data.is_mock
        ? "Demo audio is a soft tone, not speech. Use the device voice button to hear the full explanation."
        : "Spoken explanation generated by Gemini TTS.")
  );

  decodeWaveform(blob).then((peaks) => {
    if (peaks.length && state.audio.element === audio) {
      state.audio.peaks = peaks;
      drawWaveform(peaks);
    }
  });

  audio.play().catch(() => {
    setText("audio-play", "▶");
    byId("audio-play").setAttribute("aria-label", "Play audio");
  });
}

function toggleAudioPlayback() {
  const audio = state.audio.element;
  if (!audio) {
    loadAudio();
    return;
  }
  if (audio.paused) {
    audio.play().catch(() => {
      showToast("The browser blocked audio playback. Press play again.", "error");
    });
  } else {
    audio.pause();
  }
  const playing = !audio.paused;
  setText("audio-play", playing ? "❚❚" : "▶");
  byId("audio-play").setAttribute("aria-label", playing ? "Pause audio" : "Play audio");
}

function updateAudioProgress() {
  const audio = state.audio.element;
  if (!audio) return;
  const duration = Number.isFinite(audio.duration) ? audio.duration : 0;
  const current = Number.isFinite(audio.currentTime) ? audio.currentTime : 0;
  const ratio = duration > 0 ? current / duration : 0;
  byId("wave-progress").style.width = Math.max(0, Math.min(100, ratio * 100)) + "%";
  setText("audio-time", formatTime(current) + " / " + formatTime(duration));
  const playing = !audio.paused && !audio.ended;
  setText("audio-play", playing ? "❚❚" : "▶");
  byId("audio-play").setAttribute("aria-label", playing ? "Pause audio" : "Play audio");
}

/**
 * @param {number} seconds
 * @returns {string}
 */
function formatTime(seconds) {
  const safe = Math.max(0, Math.floor(seconds || 0));
  const minutes = Math.floor(safe / 60);
  return minutes + ":" + String(safe % 60).padStart(2, "0");
}

/**
 * @param {string} seed
 * @returns {number[]}
 */
function pseudoWaveform(seed) {
  let hash = 2166136261;
  for (let index = 0; index < seed.length; index += 1) {
    hash ^= seed.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  const bars = 120;
  const values = [];
  let current = hash >>> 0;
  for (let index = 0; index < bars; index += 1) {
    current = (Math.imul(current, 1664525) + 1013904223) >>> 0;
    const base = 0.18 + (current / 4294967295) * 0.82;
    const envelope = Math.sin((index / bars) * Math.PI) * 0.35 + 0.65;
    values.push(Math.max(0.08, Math.min(1, base * envelope)));
  }
  return values;
}

/**
 * @param {Blob} blob
 * @returns {Promise<number[]>}
 */
async function decodeWaveform(blob) {
  try {
    const Context = window.AudioContext || /** @type {any} */ (window).webkitAudioContext;
    if (!Context) return [];
    const context = new Context();
    const buffer = await context.decodeAudioData(await blob.arrayBuffer());
    const channel = buffer.getChannelData(0);
    const bars = 120;
    const bucket = Math.max(1, Math.floor(channel.length / bars));
    const peaks = [];
    for (let index = 0; index < bars; index += 1) {
      let peak = 0;
      const start = index * bucket;
      const end = Math.min(channel.length, start + bucket);
      for (let sample = start; sample < end; sample += 8) {
        const value = Math.abs(channel[sample]);
        if (value > peak) peak = value;
      }
      peaks.push(Math.max(0.06, Math.min(1, peak * 3.2)));
    }
    await context.close();
    return peaks;
  } catch (error) {
    return [];
  }
}

/**
 * @param {number[]} peaks
 */
function drawWaveform(peaks) {
  const canvas = /** @type {HTMLCanvasElement} */ (byId("waveform"));
  const rect = canvas.getBoundingClientRect();
  const width = Math.max(320, Math.floor(rect.width || 720));
  const height = 64;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.floor(width * ratio);
  canvas.height = Math.floor(height * ratio);
  const context = canvas.getContext("2d");
  if (!context) return;
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  context.clearRect(0, 0, width, height);

  const styles = window.getComputedStyle(document.documentElement);
  const barColor = styles.getPropertyValue("--rule-strong").trim() || "#b9a88c";
  const accent = styles.getPropertyValue("--stamp").trim() || "#8b1e1e";
  const values = peaks.length ? peaks : pseudoWaveform("nyayadost");
  const bars = values.length;
  const gap = 2;
  const barWidth = Math.max(1, (width - gap * (bars - 1)) / bars);
  const center = height / 2;

  for (let index = 0; index < bars; index += 1) {
    const value = values[index];
    const barHeight = Math.max(2, value * (height - 10));
    const x = index * (barWidth + gap);
    context.fillStyle = index / bars < 0.5 ? barColor : accent;
    context.globalAlpha = 0.55 + value * 0.35;
    context.fillRect(x, center - barHeight / 2, barWidth, barHeight);
  }
  context.globalAlpha = 1;
}

/* --------------------------------------------------------------------------
   NyayaGuide
   -------------------------------------------------------------------------- */

function bindGuide() {
  byId("guide-load").addEventListener("click", loadGuide);
  selectById("guide-type").addEventListener("change", () => {
    state.guideType = selectById("guide-type").value;
  });
  selectById("guide-language").addEventListener("change", () => {
    state.guideLanguage = selectById("guide-language").value;
  });
}

async function loadGuide() {
  const type = selectById("guide-type").value || state.guideType;
  const language = selectById("guide-language").value || state.guideLanguage;
  state.guideType = type;
  state.guideLanguage = language;
  show("guide-loading", true);
  show("guide-empty", false);
  show("guide-root", false);
  try {
    const data = await api(
      "/api/guide/" + encodeURIComponent(type) + "?language=" + encodeURIComponent(language),
      { timeout: 30000 }
    );
    state.guide = data;
    renderGuide(data);
    show("guide-root", true);
  } catch (error) {
    const apiError = /** @type {ApiError} */ (error);
    const empty = byId("guide-empty");
    empty.textContent = "";
    empty.appendChild(el("p", "", apiError.message));
    if (apiError.hint) empty.appendChild(el("p", "field-hint", apiError.hint));
    show("guide-empty", true);
    showToast(apiError.message, "error");
  } finally {
    show("guide-loading", false);
  }
}

/**
 * @param {any} data
 */
function renderGuide(data) {
  setText("guide-type-label", data.notice_type_label || "NyayaGuide");
  setText("guide-title-text", data.title || "Guide");
  setText("guide-overview", data.overview || "");
  setText("guide-native-summary", data.native_summary || "");
  setText("guide-disclaimer", data.disclaimer || "");

  const steps = byId("guide-steps");
  steps.textContent = "";
  for (const step of data.steps || []) {
    const item = el("li", "guide-step");
    const body = el("div", "");
    body.appendChild(el("strong", "", step.title || ""));
    if (step.detail) body.appendChild(el("p", "", step.detail));
    item.appendChild(body);
    steps.appendChild(item);
  }

  fillPlainList("guide-documents", data.documents || []);
  fillPlainList("guide-flags", data.lawyer_flags || [], "flag-list");
  fillPlainList("guide-mistakes", data.mistakes || [], "mistake-list");
  fillPlainList("guide-reply-points", data.reply_points || []);

  const timeline = byId("guide-timeline");
  timeline.textContent = "";
  for (const point of data.timeline || []) {
    const item = el("li", "timeline-item");
    item.appendChild(el("span", "timeline-when", point.when || ""));
    item.appendChild(el("span", "timeline-action", point.action || ""));
    timeline.appendChild(item);
  }
}

/**
 * @param {string} id
 * @param {string[]} items
 * @param {string} [extraClass]
 */
function fillPlainList(id, items, extraClass = "") {
  const list = byId(id);
  list.textContent = "";
  list.className = "plain-list" + (extraClass ? " " + extraClass : "");
  for (const item of items) {
    list.appendChild(el("li", "", item));
  }
  if (!items.length) list.appendChild(el("li", "", "None listed for this notice type."));
}

/* --------------------------------------------------------------------------
   Legal Aid Finder
   -------------------------------------------------------------------------- */

function bindLegalAid() {
  byId("aid-form").addEventListener("submit", submitLegalAid);
  selectById("aid-state").addEventListener("change", populateDistricts);
}

async function loadLegalAidOptions() {
  try {
    const data = await api("/api/legal-aid/options", { timeout: 30000, quiet: true });
    state.aidOptions = data;
    const select = selectById("aid-state");
    select.textContent = "";
    const placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.textContent = uiText("aidChooseState", "Choose a state");
    select.appendChild(placeholder);
    for (const item of data.states || []) {
      const option = document.createElement("option");
      option.value = item.name;
      option.textContent = item.name;
      select.appendChild(option);
    }
    populateDistricts();
  } catch (error) {
    const apiError = /** @type {ApiError} */ (error);
    const box = byId("aid-error");
    box.textContent = apiError.message + (apiError.hint ? " " + apiError.hint : "");
    box.removeAttribute("hidden");
  }
}

function populateDistricts() {
  const stateSelect = selectById("aid-state");
  const districtSelect = selectById("aid-district");
  const selectedState = stateSelect.value;
  state.aidState = selectedState || null;
  districtSelect.textContent = "";

  if (!selectedState || !state.aidOptions) {
    const option = document.createElement("option");
    option.value = "";
    option.textContent = uiText("aidChooseStateFirst", "Choose a state first");
    districtSelect.appendChild(option);
    return;
  }

  const found = (state.aidOptions.states || []).find((item) => item.name === selectedState);
  const placeholder = document.createElement("option");
  placeholder.value = "";
  placeholder.textContent = uiText("aidChooseDistrict", "Choose a district");
  districtSelect.appendChild(placeholder);
  if (found) {
    for (const district of found.districts || []) {
      const option = document.createElement("option");
      option.value = district.name;
      option.textContent = district.name;
      districtSelect.appendChild(option);
    }
  }
  const other = document.createElement("option");
  other.value = "__other__";
  other.textContent = uiText("aidDistrictUnlisted", "My district is not listed");
  districtSelect.appendChild(other);
}

async function submitLegalAid(event) {
  event.preventDefault();
  const box = byId("aid-error");
  box.textContent = "";
  box.setAttribute("hidden", "");

  const stateName = selectById("aid-state").value.trim();
  const districtSelectValue = selectById("aid-district").value.trim();
  const otherDistrict = inputById("aid-district-other").value.trim();
  const district = otherDistrict || (districtSelectValue === "__other__" ? "" : districtSelectValue);

  if (!stateName) {
    showAidError("Choose your state or Union Territory first.");
    return;
  }
  if (!district) {
    showAidError("Choose a district, or type your district in the box.");
    return;
  }

  const button = byId("aid-submit");
  button.setAttribute("disabled", "");
  const original = button.textContent || uiText("aidBtn", "Find free legal help");
  button.textContent = "…";
  try {
    state.legalAidQuery = { type: "search", state: stateName, district };
    const data = await api(
      "/api/legal-aid?state=" +
        encodeURIComponent(stateName) +
        "&district=" +
        encodeURIComponent(district) +
        "&language=" +
        encodeURIComponent(state.language),
      { timeout: 30000 }
    );
    renderLegalAid(data);
    show("aid-empty", false);
    show("aid-root", true);
  } catch (error) {
    const apiError = /** @type {ApiError} */ (error);
    showAidError(apiError.message + (apiError.hint ? " " + apiError.hint : ""));
    showToast(apiError.message, "error");
  } finally {
    button.removeAttribute("disabled");
    button.textContent = original;
  }
}

/**
 * @param {string} message
 */
function showAidError(message) {
  const box = byId("aid-error");
  box.textContent = message;
  box.removeAttribute("hidden");
}

/**
 * @param {any} data
 */
function renderLegalAid(data) {
  setText("aid-match-label", uiText("aidResultKicker", "District Legal Services Authority"));
  setText("aid-dlsa-name", data.dlsa_name || uiText("aidResultKicker", "District Legal Services Authority"));
  setText("aid-address", data.address || "");
  setText("aid-phone", data.phone || data.helpline || "15100");
  setText("aid-hours", data.hours || "");
  setText("aid-note", data.note || "");
  const website = /** @type {HTMLAnchorElement} */ (byId("aid-website"));
  website.href = data.website || "https://nalsa.gov.in";
  website.textContent = (data.website || "https://nalsa.gov.in").replace(/^https?:\/\//, "");

  const mapsLink = /** @type {HTMLAnchorElement | null} */ (document.getElementById("aid-maps-link"));
  if (mapsLink) {
    const q = (data.dlsa_name || "District Legal Services Authority") + ", " + (data.district || "") + ", " + (data.state || "India");
    mapsLink.href = "https://www.google.com/maps/search/?api=1&query=" + encodeURIComponent(q);
  }

  const badge = byId("aid-badge");
  badge.textContent = data.matched ? uiText("aidBadgeMatched", "Matched") : uiText("aidBadgeApprox", "Approximate");
  badge.classList.toggle("is-approx", !data.matched);

  fillPlainList("aid-eligibility", data.eligibility || []);
  fillPlainList("aid-documents", data.documents || []);

  const steps = byId("aid-steps");
  steps.textContent = "";
  for (const item of data.application_steps || []) {
    const row = el("li", "guide-step");
    const body = el("div", "");
    body.appendChild(el("p", "", item));
    row.appendChild(body);
    steps.appendChild(row);
  }
}

/* --------------------------------------------------------------------------
   Accounts and saved cases
   -------------------------------------------------------------------------- */

function noticeTypeLabel(id) {
  const options = state.bootstrap && state.bootstrap.notice_types ? state.bootstrap.notice_types : [];
  const match = options.find((option) => option.id === id);
  return match ? match.label : String(id || "Legal notice").replace(/_/g, " ");
}

function clearAuthError() {
  const box = byId("auth-error");
  box.textContent = "";
  box.setAttribute("hidden", "");
}

/**
 * @param {any} error
 */
function showAuthError(error) {
  const box = byId("auth-error");
  const message = error && error.message ? error.message : "That did not work. Please try again.";
  const hint = error && error.hint ? " " + error.hint : "";
  box.textContent = message + hint;
  box.removeAttribute("hidden");
}

function updateAccountUI() {
  const user = state.account.user;
  const button = byId("account-button");
  button.textContent = user ? user.phone : "Sign in";
  button.classList.toggle("is-signed-in", Boolean(user));
  button.setAttribute("aria-label", user ? "Open my cases, signed in as " + user.phone : "Sign in to save cases");
  show("auth-signed-out", !user);
  show("auth-signed-in", Boolean(user));
  if (user) setText("auth-phone-mask", user.phone);
  if (state.account.pendingPhone && !user) {
    inputById("auth-phone").value = state.account.pendingPhone;
  }
}

async function loadAccount() {
  try {
    const data = await api("/api/auth/me", { timeout: 15000, quiet: true });
    state.account.user = data && data.user ? data.user : null;
  } catch (error) {
    state.account.user = null;
  }
  state.account.loaded = true;
  updateAccountUI();
}

function setAuthBusy(busy) {
  state.account.busy = busy;
  for (const id of ["auth-request", "auth-verify", "auth-resend"]) {
    const button = byId(id);
    if (busy) button.setAttribute("disabled", "");
    else button.removeAttribute("disabled");
  }
}

async function requestLoginCode() {
  if (state.account.busy) return;
  clearAuthError();
  const phone = inputById("auth-phone").value.trim();
  if (!phone) {
    showAuthError({ message: "Enter your mobile number first.", hint: "For example, 98765 43210." });
    inputById("auth-phone").focus();
    return;
  }
  setAuthBusy(true);
  try {
    const data = await api("/api/auth/request-otp", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone }),
      timeout: 30000,
    });
    state.account.pendingPhone = phone;
    show("auth-code-step", true);
    if (data && data.dev_code) {
      setText("auth-dev-hint", "Development code: " + data.dev_code + ". It is also printed in the server log.");
      show("auth-dev-hint", true);
      inputById("auth-code").value = data.dev_code;
    } else {
      show("auth-dev-hint", false);
    }
    showToast("Code sent to " + ((data && data.phone) || phone) + ".", "success");
    byId("auth-code").focus();
  } catch (error) {
    showAuthError(error);
    showToast("The code could not be sent.", "error");
  } finally {
    setAuthBusy(false);
  }
}

async function verifyLoginCode() {
  if (state.account.busy) return;
  clearAuthError();
  const phone = state.account.pendingPhone || inputById("auth-phone").value.trim();
  const code = inputById("auth-code").value.trim();
  if (!phone || !code) {
    showAuthError({ message: "Enter the mobile number and the six-digit code.", hint: "" });
    return;
  }
  setAuthBusy(true);
  try {
    const data = await api("/api/auth/verify-otp", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone, code }),
      timeout: 30000,
    });
    state.account.user = data.user;
    state.account.pendingPhone = "";
    inputById("auth-code").value = "";
    updateAccountUI();
    showToast("Signed in. Your cases are now private to this number.", "success");
    await loadCases();
  } catch (error) {
    showAuthError(error);
    showToast("That code did not work.", "error");
  } finally {
    setAuthBusy(false);
  }
}

async function logoutAccount() {
  try {
    await api("/api/auth/logout", { method: "POST" });
  } catch (error) {
    /* Clear the local view even if the server call failed. */
  }
  state.account.user = null;
  state.account.pendingPhone = "";
  state.cases.items = [];
  state.cases.detail = null;
  show("case-detail", false);
  updateAccountUI();
  renderCases();
  showToast("Signed out. This browser no longer has access to your cases.", "success");
}

async function downloadAccountData() {
  try {
    const data = await api("/api/auth/account/export", { timeout: 45000 });
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "nyayadost-data-" + new Date().toISOString().slice(0, 10) + ".json";
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 2000);
    showToast("Your data download is ready.", "success");
  } catch (error) {
    const apiError = /** @type {ApiError} */ (error);
    showToast(apiError.message || "The download could not be prepared.", "error");
  }
}

async function deleteAccount() {
  const confirmed = window.confirm(
    "Delete your account and saved cases? You have 30 days to sign in again and cancel. After that, everything is removed."
  );
  if (!confirmed) return;
  try {
    const data = await api("/api/auth/account", { method: "DELETE" });
    state.account.user = null;
    state.cases.items = [];
    state.cases.detail = null;
    show("case-detail", false);
    updateAccountUI();
    renderCases();
    showToast(
      data && data.purge_after
        ? "Account scheduled for deletion. Sign in again before the grace period ends to cancel."
        : "Account scheduled for deletion.",
      "success"
    );
  } catch (error) {
    const apiError = /** @type {ApiError} */ (error);
    showToast(apiError.message || "The account could not be deleted.", "error");
  }
}

async function ensureCasesPage() {
  if (!state.account.loaded) {
    await loadAccount();
  }
  updateAccountUI();
  if (state.account.user) {
    await loadCases();
  } else {
    state.cases.items = [];
    renderCases();
  }
}

async function loadCases() {
  if (!state.account.user) {
    state.cases.items = [];
    renderCases();
    return;
  }
  state.cases.loading = true;
  show("cases-loading", true);
  show("cases-empty", false);
  try {
    const data = await api("/api/cases", { timeout: 30000 });
    state.cases.items = data && data.cases ? data.cases : [];
  } catch (error) {
    state.cases.items = [];
    const apiError = /** @type {ApiError} */ (error);
    if (apiError.status !== 401) {
      showToast(apiError.message || "Your cases could not be loaded.", "error");
    }
  } finally {
    state.cases.loading = false;
    show("cases-loading", false);
    renderCases();
  }
}

function renderCases() {
  const list = byId("cases-list");
  list.textContent = "";
  const empty = byId("cases-empty");
  const user = state.account.user;
  const items = state.cases.items || [];

  if (!user) {
    setText("cases-count", "Sign in");
    empty.textContent = "";
    empty.appendChild(
      el(
        "p",
        "",
        "Sign in to see your saved cases. When you save an explanation, its deadlines and documents appear here."
      )
    );
    show("cases-empty", true);
    return;
  }

  setText("cases-count", items.length + (items.length === 1 ? " case" : " cases"));
  if (!items.length) {
    empty.textContent = "";
    empty.appendChild(
      el("p", "", "No saved cases yet. Explain a notice and choose “Save to My cases” to keep it here.")
    );
    show("cases-empty", true);
    return;
  }

  show("cases-empty", false);
  const activeId = state.cases.detail ? state.cases.detail.id : null;
  for (const item of items) {
    const row = el("li", "");
    const button = el("button", "case-row" + (item.id === activeId ? " is-active" : ""));
    button.type = "button";
    button.setAttribute("aria-label", "Open case " + item.title);

    button.appendChild(el("span", "case-row-title", item.title || "Saved notice"));
    const metaParts = [noticeTypeLabel(item.notice_type)];
    metaParts.push(item.next_deadline ? "Next " + displayDate(item.next_deadline) : "No pending deadline");
    if (item.processing) metaParts.push("reading scan");
    button.appendChild(el("span", "case-row-meta", metaParts.join(" · ")));
    if (item.preview) {
      button.appendChild(el("span", "case-row-preview", item.preview));
    }
    button.addEventListener("click", () => openCase(item.id));
    row.appendChild(button);
    list.appendChild(row);
  }
}

async function openCase(caseId) {
  try {
    const detail = await api("/api/cases/" + encodeURIComponent(caseId), { timeout: 30000 });
    state.cases.detail = detail;
    state.cases.pollAttempts = 0;
    state.cases.audioJobId = null;
    const player = byId("case-audio-player");
    player.removeAttribute("src");
    show("case-audio-player", false);
    setText("case-audio-status", "");
    renderCaseDetail();
    show("case-detail", true);
    renderCases();
    byId("case-detail").scrollIntoView({ behavior: "smooth", block: "start" });
    if (!detail.analysis && detail.status === "open") {
      scheduleCasePoll(detail.id);
    }
  } catch (error) {
    const apiError = /** @type {ApiError} */ (error);
    showToast(apiError.message || "That case could not be opened.", "error");
  }
}

function closeCaseDetail() {
  state.cases.detail = null;
  if (state.cases.pollTimer !== null) {
    window.clearTimeout(state.cases.pollTimer);
    state.cases.pollTimer = null;
  }
  show("case-detail", false);
  renderCases();
}

function renderCaseDetail() {
  const detail = state.cases.detail;
  if (!detail) return;

  setText("case-detail-type", noticeTypeLabel(detail.notice_type));
  setText("case-detail-title", detail.title || "Saved notice");
  const savedMeta = [
    "Saved " + displayDate(detail.created_at),
    languageName(detail.language),
    detail.next_deadline ? "Next deadline " + displayDate(detail.next_deadline) : "No pending deadline",
  ];
  setText("case-detail-meta", savedMeta.join(" · "));
  show("case-detail-processing", !detail.analysis && detail.status === "open");
  show("case-detail-failed", !detail.analysis && detail.status === "failed");

  const deadlineList = byId("case-deadlines");
  deadlineList.textContent = "";
  const deadlines = detail.deadlines || [];
  if (!deadlines.length) {
    deadlineList.appendChild(el("li", "case-deadline-meta", "No deadlines were found in this notice."));
  }
  for (const deadline of deadlines) {
    const done = deadline.status === "done";
    const item = el("li", "case-deadline-item" + (done ? " is-done" : ""));
    const toggle = el("button", "case-deadline-toggle", done ? "✓" : "");
    toggle.type = "button";
    toggle.setAttribute("aria-label", done ? "Mark this deadline pending" : "Mark this deadline done");
    toggle.addEventListener("click", () => toggleDeadline(deadline.id, done ? "pending" : "done"));
    const body = el("div", "");
    body.appendChild(el("span", "case-deadline-label", deadline.label));
    const days = Number(deadline.days_remaining);
    let when = displayDate(deadline.due_date);
    if (!Number.isNaN(days)) {
      if (days === 0) when += " · today";
      else if (days === 1) when += " · 1 day left";
      else if (days > 1) when += " · " + days + " days left";
      else when += " · " + Math.abs(days) + " days ago";
    }
    const note = deadline.status === "done" ? "Done" : deadline.status === "dismissed" ? "Dismissed" : deadline.source;
    body.appendChild(el("span", "case-deadline-meta", when + " · " + note));
    item.appendChild(toggle);
    item.appendChild(body);
    deadlineList.appendChild(item);
  }

  const docList = byId("case-documents");
  docList.textContent = "";
  const documents = detail.documents || [];
  if (!documents.length) {
    docList.appendChild(el("li", "case-deadline-meta", "No documents are attached."));
  }
  for (const documentItem of documents) {
    const item = el("li", "case-doc-item");
    const body = el("div", "");
    const link = document.createElement("a");
    link.textContent = documentItem.filename || "Notice";
    link.href =
      "/api/cases/" +
      encodeURIComponent(detail.id) +
      "/documents/" +
      encodeURIComponent(documentItem.id) +
      "/download";
    link.rel = "noopener";
    body.appendChild(link);
    const statusText =
      documentItem.status === "ocr_queued"
        ? "Reading the scan in the background"
        : documentItem.status === "failed"
          ? "Could not read this scan"
          : documentItem.status;
    const size = documentItem.size_bytes
      ? " · " + Math.max(1, Math.round(documentItem.size_bytes / 1024)) + " KB"
      : "";
    body.appendChild(el("span", "case-doc-status", String(statusText || "Saved") + size));
    item.appendChild(body);
    docList.appendChild(item);
  }

  const analysisRoot = byId("case-analysis");
  if (detail.analysis) {
    show("case-analysis", true);
    setText("case-analysis-title", detail.analysis.summary_title || detail.title);
    setText("case-analysis-summary", detail.analysis.summary_body || "");
    const steps = byId("case-analysis-steps");
    steps.textContent = "";
    for (const step of (detail.analysis.steps || []).slice(0, 6)) {
      steps.appendChild(el("li", "", step.title + " — " + step.detail));
    }
    show("case-audio", true);
  } else {
    show("case-analysis", false);
  }
}

async function toggleDeadline(deadlineId, status) {
  try {
    const updated = await api("/api/deadlines/" + encodeURIComponent(deadlineId), {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    if (state.cases.detail) {
      const match = (state.cases.detail.deadlines || []).find((item) => item.id === deadlineId);
      if (match) match.status = updated.status;
      renderCaseDetail();
    }
    await loadCases();
  } catch (error) {
    const apiError = /** @type {ApiError} */ (error);
    showToast(apiError.message || "The deadline could not be updated.", "error");
  }
}

function scheduleCasePoll(caseId) {
  if (state.cases.pollTimer !== null) {
    window.clearTimeout(state.cases.pollTimer);
    state.cases.pollTimer = null;
  }
  state.cases.pollAttempts += 1;
  if (state.cases.pollAttempts > 40) return;
  state.cases.pollTimer = window.setTimeout(async () => {
    state.cases.pollTimer = null;
    try {
      const detail = await api("/api/cases/" + encodeURIComponent(caseId));
      if (state.cases.detail && state.cases.detail.id === caseId) {
        state.cases.detail = detail;
        renderCaseDetail();
      }
      if (!detail.analysis) {
        scheduleCasePoll(caseId);
      } else {
        await loadCases();
      }
    } catch (error) {
      /* Stop polling on a network or auth error; the user can reopen the case. */
    }
  }, 3000);
}

async function deleteCurrentCase() {
  const detail = state.cases.detail;
  if (!detail) return;
  const confirmed = window.confirm("Delete this saved case? It will be removed after the grace period.");
  if (!confirmed) return;
  try {
    await api("/api/cases/" + encodeURIComponent(detail.id), { method: "DELETE" });
    state.cases.detail = null;
    show("case-detail", false);
    await loadCases();
    showToast("Case scheduled for deletion.", "success");
  } catch (error) {
    const apiError = /** @type {ApiError} */ (error);
    showToast(apiError.message || "The case could not be deleted.", "error");
  }
}

async function saveCurrentCase() {
  if (!state.analysis) return;
  if (!state.account.user) {
    showToast("Sign in to save this case. It stays private to your mobile number.", "info");
    setPage("cases", true);
    window.setTimeout(() => byId("auth-phone").focus(), 250);
    return;
  }
  const button = byId("save-case");
  const original = button.textContent || "Save to My cases";
  button.setAttribute("disabled", "");
  button.textContent = "Saving…";
  const source = state.analysis.source || {};
  const text = state.analysis.original_text || state.analysis.summary_body || "";
  try {
    const detail = await api("/api/cases/text", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text,
        language: state.analysis.language || state.language,
        source_name: source.name || "Pasted notice",
      }),
      timeout: 60000,
    });
    state.cases.detail = detail;
    renderCaseDetail();
    show("case-detail", true);
    await loadCases();
    setPage("cases", true);
    showToast("Saved to My cases.", "success");
    byId("case-detail").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) {
    const apiError = /** @type {ApiError} */ (error);
    showToast(apiError.message || "The case could not be saved.", "error");
    if (apiError.status === 401) {
      state.account.user = null;
      updateAccountUI();
    }
  } finally {
    button.removeAttribute("disabled");
    button.textContent = original;
  }
}

function renderAudioJobStatus(message) {
  setText("case-audio-status", message);
}

function pollAudioJob(jobId, attempt) {
  window.setTimeout(async () => {
    try {
      const job = await api("/api/jobs/" + encodeURIComponent(jobId), { quiet: true });
      if (job.status === "done") {
        const player = byId("case-audio-player");
        player.src = "/api/jobs/" + encodeURIComponent(jobId) + "/audio";
        show("case-audio-player", true);
        renderAudioJobStatus("Audio ready.");
        return;
      }
      if (job.status === "failed") {
        renderAudioJobStatus(job.error || "Audio could not be generated.");
        return;
      }
      renderAudioJobStatus(attempt > 0 ? "Generating audio…" : "Queued…");
      if (attempt < 30) pollAudioJob(jobId, attempt + 1);
      else renderAudioJobStatus("Still generating. Reopen the case in a minute.");
    } catch (error) {
      renderAudioJobStatus("Audio status could not be checked.");
    }
  }, 2000);
}

async function createCaseAudio() {
  const detail = state.cases.detail;
  if (!detail || !detail.analysis) return;
  const text = detail.analysis.tts_text || detail.analysis.summary_body || "";
  if (!text) {
    showToast("There is no text to read in this case.", "error");
    return;
  }
  const button = byId("case-audio");
  button.setAttribute("disabled", "");
  try {
    const job = await api("/api/jobs/tts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, language: detail.language }),
      timeout: 30000,
    });
    state.cases.audioJobId = job.id;
    if (job.status === "failed") {
      renderAudioJobStatus(job.error || "The background worker is not running.");
    } else {
      renderAudioJobStatus("Queued…");
      pollAudioJob(job.id, 0);
    }
  } catch (error) {
    const apiError = /** @type {ApiError} */ (error);
    renderAudioJobStatus(apiError.message || "Audio could not be requested.");
  } finally {
    button.removeAttribute("disabled");
  }
}

function bindCases() {
  byId("account-button").addEventListener("click", () => {
    setPage("cases", true);
    if (!state.account.user) {
      window.setTimeout(() => byId("auth-phone").focus(), 250);
    }
  });
  byId("auth-request").addEventListener("click", requestLoginCode);
  byId("auth-resend").addEventListener("click", requestLoginCode);
  byId("auth-verify").addEventListener("click", verifyLoginCode);
  byId("auth-logout").addEventListener("click", logoutAccount);
  byId("auth-export").addEventListener("click", downloadAccountData);
  byId("auth-delete").addEventListener("click", deleteAccount);
  byId("case-back").addEventListener("click", closeCaseDetail);
  byId("case-delete").addEventListener("click", deleteCurrentCase);
  byId("save-case").addEventListener("click", saveCurrentCase);
  byId("case-audio").addEventListener("click", createCaseAudio);

  byId("auth-phone").addEventListener("keydown", (event) => {
    if (event.key === "Enter") requestLoginCode();
  });
  byId("auth-code").addEventListener("keydown", (event) => {
    if (event.key === "Enter") verifyLoginCode();
  });
}

/* --------------------------------------------------------------------------
   Language switching
   -------------------------------------------------------------------------- */

async function changeLanguage(explicitCode) {
  const selected = typeof explicitCode === "string" ? explicitCode : selectById("language-select").value;
  if (!selected || selected === state.language) return;
  state.language = selected;
  state.guideLanguage = selected;
  writeStorage(STORAGE.language, selected);
  selectById("language-select").value = selected;
  const headerLangSelect = document.getElementById("header-language-select");
  if (headerLangSelect) /** @type {HTMLSelectElement} */ (headerLangSelect).value = selected;
  const mobileLangSelect = document.getElementById("mobile-language-select");
  if (mobileLangSelect) /** @type {HTMLSelectElement} */ (mobileLangSelect).value = selected;
  selectById("guide-language").value = selected;
  syncLanguagePills();
  applyWebsiteLanguage(selected);
  showToast("Switching the whole website to " + languageName(selected) + "…", "info");

  try {
    const data = await api("/api/bootstrap?language=" + encodeURIComponent(selected));
    applyBootstrap(data);
    selectById("guide-language").value = selected;
  } catch (error) {
    /* The analysis can still be re-run even if labels did not refresh. */
  }

  if (state.analysis) {
    const sourceText = state.analysis.original_text;
    const sourceName = state.analysis.source && state.analysis.source.name ? state.analysis.source.name : "Pasted notice";
    await performAnalysis(() =>
      api("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: sourceText, language: selected, source_name: sourceName }),
        timeout: 45000,
      })
    );
  }

  if (state.guide) {
    await loadGuide();
  }

  if (state.legalAidQuery) {
    try {
      const q = state.legalAidQuery;
      const url =
        q.type === "nearest"
          ? "/api/legal-aid/nearest?lat=" +
            encodeURIComponent(String(q.lat)) +
            "&lon=" +
            encodeURIComponent(String(q.lon)) +
            "&language=" +
            encodeURIComponent(selected)
          : "/api/legal-aid?state=" +
            encodeURIComponent(q.state) +
            "&district=" +
            encodeURIComponent(q.district) +
            "&language=" +
            encodeURIComponent(selected);
      const aidData = await api(url, { timeout: 30000 });
      renderLegalAid(aidData);
    } catch {
      /* Preserve existing aid card if refresh fails. */
    }
  }
}

/* --------------------------------------------------------------------------
   Init
   -------------------------------------------------------------------------- */

/* --------------------------------------------------------------------------
   Navigation & Multi-page views
   -------------------------------------------------------------------------- */

/**
 * Switch top-level view between workspace, guide, and legal-aid.
 * @param {string} page
 * @param {boolean} [updateHistory=true]
 */
function setPage(page, updateHistory = true) {
  const validPages = ["workspace", "guide", "legal-aid", "cases"];
  if (!validPages.includes(page)) {
    page = "workspace";
  }

  document.documentElement.setAttribute("data-page", page);

  const navLinks = document.querySelectorAll("[data-nav]");
  navLinks.forEach((link) => {
    const target = link.getAttribute("data-nav");
    if (target === page) {
      link.classList.add("is-active");
      link.setAttribute("aria-current", "page");
    } else {
      link.classList.remove("is-active");
      link.removeAttribute("aria-current");
    }
  });

  let path = "/";
  let title = "BRIEFCASE — Understand any legal notice";
  if (page === "guide") {
    path = "/guide";
    title = "Legal Guides — Know your rights | BRIEFCASE";
  } else if (page === "legal-aid") {
    path = "/legal-aid";
    title = "Free Legal Aid — Pune & India DLSA | BRIEFCASE";
  } else if (page === "cases") {
    path = "/cases";
    title = "My Cases — Saved privately | BRIEFCASE";
  }

  document.title = title;

  if (updateHistory) {
    if (window.location.pathname !== path) {
      window.history.pushState({ page }, "", path);
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  if (page === "cases") {
    ensureCasesPage();
  } else if (page === "guide" && !state.guide) {
    loadGuide();
  }
}

function resolvePageFromUrl() {
  const pathname = window.location.pathname.replace(/\/+$/, "") || "/";
  const hash = window.location.hash.toLowerCase();
  if (pathname === "/guide" || hash === "#guide") return "guide";
  if (pathname === "/legal-aid" || hash === "#legal-aid") return "legal-aid";
  if (pathname === "/cases" || hash === "#cases") return "cases";
  return "workspace";
}

function bindNavigation() {
  window.addEventListener("popstate", (e) => {
    const page = (e.state && e.state.page) || resolvePageFromUrl();
    setPage(page, false);
  });

  document.addEventListener("click", (e) => {
    const target = /** @type {HTMLElement | null} */ (e.target);
    const link = target ? /** @type {HTMLAnchorElement | null} */ (target.closest("a")) : null;
    if (!link) return;

    const navAttr = link.getAttribute("data-nav");
    const href = link.getAttribute("href") || "";
    if (link.hasAttribute("download") || link.target === "_blank") {
      return;
    }

    let page = navAttr;
    if (!page) {
      if (href === "/guide" || href === "#guide") page = "guide";
      else if (href === "/legal-aid" || href === "#legal-aid") page = "legal-aid";
      else if (href === "/cases" || href === "#cases") page = "cases";
      else if (href === "/" || href === "#workspace") page = "workspace";
    }

    if (page) {
      e.preventDefault();
      closeMobileMenu();
      setPage(page, true);
      return;
    }
  });

  const brand = document.querySelector(".brand");
  if (brand) {
    brand.addEventListener("click", (e) => {
      e.preventDefault();
      setPage("workspace", true);
    });
  }

  setPage(resolvePageFromUrl(), false);
}

function bindGlobalErrors() {
  window.addEventListener("offline", () => {
    showToast("You are offline. Pasted-text features need the local server to be running.", "error");
  });
  window.addEventListener("online", () => {
    showToast("You are back online.", "success");
  });
}

async function init() {
  bindTheme();
  bindTextSizeToggle();
  bindMobileMenu();
  bindNavigation();
  bindInput();
  bindUpload();
  bindCamera();
  bindVisionInspector();
  bindDictation();
  bindResultTabs();
  bindResultActions();
  bindAudio();
  bindAskCompanion();
  bindReplyCustomizer();
  bindSmartReminders();
  bindHighlightFilters();
  bindPersonalizedGuide();
  bindVoiceChatbot();
  bindGuide();
  bindLegalAid();
  bindLegalAidPreset();
  bindNearestLegalAid();
  bindCaregiverShare();
  bindGuidedMode();
  bindCases();
  bindGlobalErrors();
  checkDueReminders();
  initBriefcaseAnimations();
  registerServiceWorker();

  selectById("language-select").addEventListener("change", () => changeLanguage());
  const headerLangSelect = document.getElementById("header-language-select");
  if (headerLangSelect) {
    headerLangSelect.addEventListener("change", () => {
      changeLanguage(/** @type {HTMLSelectElement} */ (headerLangSelect).value);
    });
  }
  applyWebsiteLanguage(state.language);

  await loadBootstrap();
  const initialPage = resolvePageFromUrl();
  const startupTasks = [loadLegalAidOptions(), loadAccount()];
  if (initialPage === "guide") startupTasks.push(loadGuide());
  await Promise.allSettled(startupTasks);

  if (initialPage === "cases") {
    await ensureCasesPage();
  }

  if (!state.bootstrap) {
    showInputError(
      "BRIEFCASE could not load its starter data.",
      "Make sure the server is running, then refresh this page."
    );
  }
}

/* --------------------------------------------------------------------------
   Suitcase Extensions: Language pills, Live Camera, Vision Boxes, Live Q&A, Reply
   -------------------------------------------------------------------------- */

function syncLanguagePills() {
  document.querySelectorAll("[data-quick-lang]").forEach((pill) => {
    const code = /** @type {HTMLElement} */ (pill).dataset.quickLang;
    pill.classList.toggle("is-active", code === state.language);
  });
}

let cameraStream = null;

function bindCamera() {
  byId("camera-start").addEventListener("click", startCamera);
  byId("camera-stop").addEventListener("click", stopCamera);
  byId("camera-capture").addEventListener("click", captureCameraFrame);
}

async function startCamera() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    setText("camera-status", "Live camera is not supported in this browser. Use Photo / PDF upload instead.");
    return;
  }
  try {
    cameraStream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: "environment" },
      audio: false,
    });
    const video = /** @type {HTMLVideoElement} */ (byId("camera-video"));
    video.srcObject = cameraStream;
    video.removeAttribute("hidden");
    show("camera-placeholder", false);
    show("camera-stop", true);
    byId("camera-capture").removeAttribute("disabled");
    setText("camera-status", "Camera active. Hold the legal notice steady and click Capture & preview.");
  } catch (error) {
    setText("camera-status", "Camera permission was denied or unavailable. Use Photo / PDF upload instead.");
    showToast("Could not access camera.", "error");
  }
}

function stopCamera() {
  if (cameraStream) {
    cameraStream.getTracks().forEach((t) => t.stop());
    cameraStream = null;
  }
  const video = document.getElementById("camera-video");
  if (video) {
    /** @type {HTMLVideoElement} */ (video).srcObject = null;
    video.setAttribute("hidden", "");
  }
  const ph = document.getElementById("camera-placeholder");
  if (ph) ph.removeAttribute("hidden");
  const stopBtn = document.getElementById("camera-stop");
  if (stopBtn) stopBtn.setAttribute("hidden", "");
  const capBtn = document.getElementById("camera-capture");
  if (capBtn) capBtn.setAttribute("disabled", "");
}

function captureCameraFrame() {
  const video = /** @type {HTMLVideoElement} */ (byId("camera-video"));
  const canvas = /** @type {HTMLCanvasElement} */ (byId("camera-canvas"));
  if (!video.videoWidth || !video.videoHeight) return;
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
  canvas.toBlob(
    (blob) => {
      if (!blob) return;
      const file = new File([blob], "camera-notice.jpg", { type: "image/jpeg" });
      stopCamera();
      setInputMode("upload");
      selectPdf(file);
    },
    "image/jpeg",
    0.92
  );
}

function bindVisionInspector() {
  byId("vision-inspect-btn").addEventListener("click", inspectCurrentImage);
}

async function inspectCurrentImage() {
  if (!state.selectedFile || !state.selectedFile.type.startsWith("image/")) {
    showToast("Upload or capture a notice photo first.", "info");
    return;
  }
  const btn = byId("vision-inspect-btn");
  btn.setAttribute("disabled", "");
  btn.textContent = "Scanning…";
  setText("vision-inspect-note", "Running Gemini Vision + Google Cloud Vision OCR block detection…");
  try {
    const form = new FormData();
    form.append("file", state.selectedFile, state.selectedFile.name);
    form.append("language", state.language);
    const data = await api("/api/vision/inspect", { method: "POST", body: form, timeout: 45000 });
    const container = byId("vision-boxes");
    container.textContent = "";
    const blocks = data.blocks || [];
    blocks.forEach((b, idx) => {
      const box = el("div", "vision-box");
      box.style.left = (b.x * 100).toFixed(2) + "%";
      box.style.top = (b.y * 100).toFixed(2) + "%";
      box.style.width = (b.width * 100).toFixed(2) + "%";
      box.style.height = (b.height * 100).toFixed(2) + "%";
      box.title = b.text;
      if (idx < 6) {
        const tag = el(
          "span",
          "vision-box-tag",
          b.confidence > 0 ? Math.round(b.confidence * 100) + "%" : "Block " + (idx + 1)
        );
        box.appendChild(tag);
      }
      container.appendChild(box);
    });
    const modeNote = data.cloud_vision_configured && !data.cloud_vision_is_mock
      ? "Google Cloud Vision detected " + blocks.length + " OCR blocks in " + data.latency_ms + " ms."
      : "Showing " + blocks.length + " estimated layout blocks (" + data.cloud_vision_provider + ").";
    setText("vision-inspect-note", data.warning ? modeNote + " " + data.warning : modeNote);
    showToast("Vision inspection complete.", "success");
  } catch (error) {
    const apiError = /** @type {ApiError} */ (error);
    setText("vision-inspect-note", apiError.message || "Vision inspection could not complete.");
    showToast(apiError.message || "Vision inspection failed.", "error");
  } finally {
    btn.removeAttribute("disabled");
    btn.textContent = "Inspect OCR Boxes";
  }
}

/** @type {WebSocket | null} */
let liveSocket = null;

function bindAskCompanion() {
  byId("ask-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const input = inputById("ask-input");
    const q = input.value.trim();
    if (!q) return;
    input.value = "";
    sendAskQuestion(q);
  });

  document.querySelectorAll("[data-ask-prompt]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const prompt = /** @type {HTMLElement} */ (btn).dataset.askPrompt;
      if (prompt) sendAskQuestion(prompt);
    });
  });

  byId("live-connect-btn").addEventListener("click", toggleLiveSession);
}

async function toggleLiveSession() {
  if (liveSocket && liveSocket.readyState === WebSocket.OPEN) {
    liveSocket.close();
    liveSocket = null;
    setText("live-connect-btn", "Start Live Session");
    setText("live-status-note", "Live session closed. You can still ask questions via Gemini Q&A.");
    return;
  }
  const btn = byId("live-connect-btn");
  btn.setAttribute("disabled", "");
  btn.textContent = "Connecting…";
  try {
    const tokenData = await api("/api/live/token", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        language: state.language,
        notice_summary: state.analysis ? state.analysis.summary_body : "",
      }),
      timeout: 20000,
    });
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(proto + "//" + window.location.host + (tokenData.ws_bridge_path || "/api/live/ws"));
    ws.addEventListener("open", () => {
      liveSocket = ws;
      btn.removeAttribute("disabled");
      btn.textContent = "Disconnect Live";
      const tokenNote = tokenData.token ? "Ephemeral token minted · " : "";
      setText(
        "live-status-note",
        tokenNote + "Gemini Live companion connected (" + tokenData.model + "). Ask anything below!"
      );
      showToast("Live companion connected.", "success");
    });
    ws.addEventListener("message", (event) => {
      try {
        const msg = JSON.parse(event.data);
        if (msg.type === "reply") {
          appendAskMessage("bot", msg.text, {
            provider: msg.provider,
            model: msg.model,
            latency_ms: msg.latency_ms,
            is_mock: msg.is_mock,
          });
          if (msg.audio_base64 && !msg.audio_is_mock) {
            playBase64Audio(msg.audio_base64, msg.audio_mime_type || "audio/wav");
          } else if (msg.audio_is_mock && inputById("ask-speak-toggle").checked) {
            speakText(msg.text, state.language);
          }
        }
      } catch (err) {
        /* Ignore malformed websocket frame */
      }
    });
    ws.addEventListener("close", () => {
      liveSocket = null;
      btn.removeAttribute("disabled");
      btn.textContent = "Start Live Session";
    });
  } catch (error) {
    btn.removeAttribute("disabled");
    btn.textContent = "Start Live Session";
    showToast("Could not connect live session; falling back to standard Q&A.", "info");
  }
}

/**
 * @param {"user" | "bot"} role
 * @param {string} text
 * @param {{ provider?: string, model?: string, latency_ms?: number, is_mock?: boolean, actions?: string[] }} [meta]
 */
function appendAskMessage(role, text, meta = {}) {
  const thread = byId("ask-thread");
  if (thread.firstElementChild && thread.firstElementChild.classList.contains("field-hint")) {
    thread.textContent = "";
  }
  const bubble = el("div", "ask-msg " + (role === "user" ? "is-user" : "is-bot"));
  bubble.appendChild(el("p", "", text));
  if (meta.actions && meta.actions.length) {
    const ul = el("ul", "ask-actions-list");
    for (const act of meta.actions) ul.appendChild(el("li", "", act));
    bubble.appendChild(ul);
  }
  if (role === "bot" && (meta.provider || meta.model)) {
    const metaRow = el(
      "div",
      "ask-msg-meta",
      [
        meta.model || "",
        meta.provider || "",
        meta.is_mock ? "offline fallback" : "live",
        meta.latency_ms ? meta.latency_ms + " ms" : "",
      ]
        .filter(Boolean)
        .join(" · ")
    );
    bubble.appendChild(metaRow);
  }
  thread.appendChild(bubble);
  thread.scrollTop = thread.scrollHeight;
}

async function sendAskQuestion(question) {
  if (!state.analysis) {
    showToast("Decode a notice first before asking follow-up questions.", "info");
    return;
  }
  appendAskMessage("user", question);
  const speak = inputById("ask-speak-toggle").checked;

  if (liveSocket && liveSocket.readyState === WebSocket.OPEN) {
    liveSocket.send(
      JSON.stringify({
        type: "turn",
        text: question,
        language: state.language,
        notice_text: state.analysis.original_text,
        notice_type: state.analysis.notice_type,
        summary_body: state.analysis.summary_body,
        speak,
      })
    );
    return;
  }

  const submitBtn = byId("ask-submit");
  submitBtn.setAttribute("disabled", "");
  submitBtn.textContent = "…";
  try {
    const res = await api("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question,
        notice_text: state.analysis.original_text,
        language: state.language,
        notice_type: state.analysis.notice_type,
        summary_body: state.analysis.summary_body,
      }),
      timeout: 45000,
    });
    appendAskMessage("bot", res.answer, {
      provider: res.provider,
      model: res.model,
      latency_ms: res.latency_ms,
      is_mock: res.is_mock,
      actions: res.suggested_actions,
    });
    if (speak) {
      speakText(res.answer, state.language);
    }
  } catch (error) {
    const apiError = /** @type {ApiError} */ (error);
    appendAskMessage("bot", apiError.message || "Could not answer right now.", {
      provider: "error",
    });
  } finally {
    submitBtn.removeAttribute("disabled");
    submitBtn.textContent = "Ask";
  }
}

function playBase64Audio(b64, mimeType) {
  try {
    const bin = window.atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
    const blob = new Blob([bytes], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);
    audio.play().catch(() => {});
  } catch (err) {
    /* Ignore audio playback failure */
  }
}

function bindReplyCustomizer() {
  byId("reply-customize-btn").addEventListener("click", customizeReplyDraft);
}

async function customizeReplyDraft() {
  if (!state.analysis) return;
  const facts = textareaById("reply-user-facts").value.trim();
  if (facts.length < 3) {
    showToast("Add a short note about your situation or payment first.", "info");
    return;
  }
  const btn = byId("reply-customize-btn");
  btn.setAttribute("disabled", "");
  btn.textContent = "Tailoring…";
  setText("reply-customize-status", "Asking Gemini to incorporate your facts safely…");
  try {
    const res = await api("/api/reply/customize", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        notice_type: state.analysis.notice_type,
        base_template: state.analysis.reply ? state.analysis.reply.template : "",
        user_facts: facts,
        sender_name: inputById("reply-sender-name").value.trim(),
        recipient_name: inputById("reply-recipient-name").value.trim(),
        language: state.language,
      }),
      timeout: 45000,
    });
    setText("reply-template", res.customized_reply);
    if (state.analysis.reply) state.analysis.reply.template = res.customized_reply;
    setText(
      "reply-customize-status",
      (res.is_mock ? "Template fallback" : "Tailored by " + res.model) + " in " + res.latency_ms + " ms."
    );
    showToast("Preliminary reply updated.", "success");
  } catch (error) {
    const apiError = /** @type {ApiError} */ (error);
    setText("reply-customize-status", apiError.message || "Could not tailor draft.");
  } finally {
    btn.removeAttribute("disabled");
    btn.textContent = "Tailor draft with Gemini";
  }
}

function bindLegalAidPreset() {
  const btn = document.getElementById("aid-pune-preset");
  if (!btn) return;
  btn.addEventListener("click", () => {
    const stateSelect = selectById("aid-state");
    stateSelect.value = "Maharashtra";
    populateDistricts();
    selectById("aid-district").value = "Pune";
    inputById("aid-district-other").value = "";
    byId("aid-form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  });
}

/* --------------------------------------------------------------------------
   BRIEFCASE Full-Site i18n, Large-Print Accessibility & Senior Voice Helper
   -------------------------------------------------------------------------- */

/**
 * @param {string} code
 */
function applyWebsiteLanguage(code) {
  const catalog = /** @type {Record<string, Record<string, string>> | undefined} */ (
    /** @type {any} */ (window).BRIEFCASE_I18N
  );
  if (!catalog) return;
  const dict = catalog[code] || catalog.en;
  if (!dict) return;

  document.documentElement.lang = code;
  document.querySelectorAll("[data-i18n]").forEach((node) => {
    const key = node.getAttribute("data-i18n");
    if (key && dict[key]) {
      node.textContent = dict[key];
    }
  });

  document.querySelectorAll("[data-i18n-placeholder]").forEach((node) => {
    const key = node.getAttribute("data-i18n-placeholder");
    if (key && dict[key]) {
      node.setAttribute("placeholder", dict[key]);
    }
  });

  document.querySelectorAll("[data-i18n-prompt]").forEach((node) => {
    const key = node.getAttribute("data-i18n-prompt");
    if (key && dict[key]) {
      /** @type {HTMLElement} */ (node).dataset.askPrompt = dict[key];
    }
  });

  const botInput = document.getElementById("voice-bot-input");
  if (botInput && dict.botPlaceholder) {
    botInput.setAttribute("placeholder", dict.botPlaceholder);
  }
  const mainInput = document.getElementById("espresso-question");
  if (mainInput && dict.botPlaceholder) {
    mainInput.setAttribute("placeholder", dict.botPlaceholder);
  }
  document.querySelectorAll(".bot-welcome-msg").forEach((welcomeNode) => {
    if (dict.botWelcome) welcomeNode.textContent = dict.botWelcome;
  });

  // Update dynamic status indicators so no old English string persists
  updateCharCount();
  if (!state.analysis) {
    setText("result-panel-note", dict.waitingNote || "Waiting for a notice");
  }
  const aidStatePlaceholder = document.querySelector('#aid-state option[value=""]');
  if (aidStatePlaceholder && dict.aidChooseState) aidStatePlaceholder.textContent = dict.aidChooseState;
  const aidDistPlaceholder = document.querySelector('#aid-district option[value=""]');
  if (aidDistPlaceholder) {
    aidDistPlaceholder.textContent = state.aidState
      ? dict.aidChooseDistrict || "Choose a district"
      : dict.aidChooseStateFirst || "Choose a state first";
  }
  const aidOtherOpt = document.querySelector('#aid-district option[value="__other__"]');
  if (aidOtherOpt && dict.aidDistrictUnlisted) aidOtherOpt.textContent = dict.aidDistrictUnlisted;
}

function bindTextSizeToggle() {
  const btn = document.getElementById("text-size-toggle");
  if (!btn) return;
  const saved = readStorage("briefcase.largeText") === "1";
  document.documentElement.classList.toggle("is-large-text", saved);
  btn.classList.toggle("is-active", saved);
  btn.setAttribute("aria-pressed", String(saved));

  btn.addEventListener("click", () => {
    const next = !document.documentElement.classList.contains("is-large-text");
    document.documentElement.classList.toggle("is-large-text", next);
    btn.classList.toggle("is-active", next);
    btn.setAttribute("aria-pressed", String(next));
    writeStorage("briefcase.largeText", next ? "1" : "0");
    showToast(next ? "Large text enabled for easier reading." : "Standard text size restored.", "info");
  });
}

/** @type {any} */
let botRecognition = null;
/** @type {MediaRecorder | null} */
let botMediaRecorder = null;
/** @type {Blob[]} */
let botAudioChunks = [];
let botListening = false;

function openVoiceBot(autoListen = false) {
  const drawer = byId("voice-bot-drawer");
  const fab = byId("voice-bot-fab");
  drawer.removeAttribute("hidden");
  document.body.classList.add("bot-drawer-open");
  fab.setAttribute("aria-expanded", "true");
  if (autoListen && !botListening) {
    toggleBotMic();
  }
}

function closeVoiceBot() {
  const drawer = byId("voice-bot-drawer");
  const fab = byId("voice-bot-fab");
  drawer.setAttribute("hidden", "");
  document.body.classList.remove("bot-drawer-open");
  fab.setAttribute("aria-expanded", "false");
  stopBotMic();
}

function addBotBubble(role, text, isWelcome = false) {
  const targets = ["voice-bot-messages", "main-bot-messages"];
  /** @type {HTMLElement[]} */
  const created = [];
  for (const id of targets) {
    const list = document.getElementById(id);
    if (!list) continue;
    const bubble = el("div", "bot-bubble " + (role === "user" ? "is-user" : "is-bot") + (isWelcome ? " bot-welcome-msg" : ""));
    bubble.textContent = text;
    list.appendChild(bubble);
    list.scrollTop = list.scrollHeight;
    created.push(bubble);
  }
  return {
    set textContent(val) {
      for (const node of created) node.textContent = val;
    },
  };
}

function bindVoiceChatbot() {
  const fab = document.getElementById("voice-bot-fab");
  const drawer = document.getElementById("voice-bot-drawer");
  if (!fab || !drawer) return;

  const catalog = /** @type {any} */ (window).BRIEFCASE_I18N || {};
  const dict = catalog[state.language] || catalog.en || {};
  addBotBubble("bot", dict.botWelcome || "Namaste! Tap the big mic button and ask me anything.", true);

  fab.addEventListener("click", () => {
    if (drawer.hasAttribute("hidden")) openVoiceBot(false);
    else closeVoiceBot();
  });
  byId("voice-bot-close").addEventListener("click", closeVoiceBot);

  const mainMicBtn = document.getElementById("main-bot-mic");
  if (mainMicBtn) {
    mainMicBtn.addEventListener("click", toggleBotMic);
  }

  const mainAutospeak = document.getElementById("main-bot-autospeak");
  const drawerAutospeak = document.getElementById("voice-bot-autospeak");
  if (mainAutospeak && drawerAutospeak) {
    mainAutospeak.addEventListener("change", () => {
      /** @type {HTMLInputElement} */ (drawerAutospeak).checked = /** @type {HTMLInputElement} */ (mainAutospeak).checked;
    });
    drawerAutospeak.addEventListener("change", () => {
      /** @type {HTMLInputElement} */ (mainAutospeak).checked = /** @type {HTMLInputElement} */ (drawerAutospeak).checked;
    });
  }

  const espressoForm = document.getElementById("espresso-quick-form");
  if (espressoForm) {
    espressoForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const q = inputById("espresso-question").value.trim();
      if (q) {
        handleBotUserText(q);
        inputById("espresso-question").value = "";
      }
    });
  }

  byId("voice-bot-mic").addEventListener("click", toggleBotMic);

  byId("voice-bot-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const input = inputById("voice-bot-input");
    const q = input.value.trim();
    if (!q) return;
    input.value = "";
    handleBotUserText(q);
  });

  document.querySelectorAll("[data-bot-intent]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const intent = /** @type {HTMLElement} */ (btn).dataset.botIntent || "";
      handleBotIntent(intent);
    });
  });
}

function setBotMicUi(listening) {
  botListening = listening;
  const catalog = /** @type {any} */ (window).BRIEFCASE_I18N || {};
  const dict = catalog[state.language] || catalog.en || {};
  const label = listening ? (dict.botMicListening || "LISTENING… TAP TO STOP") : (dict.botMicIdle || "TAP & SPEAK YOUR QUESTION");

  for (const [btnId, lblId] of [["voice-bot-mic", "voice-bot-mic-label"], ["main-bot-mic", "main-bot-mic-label"]]) {
    const micBtn = document.getElementById(btnId);
    if (micBtn) {
      micBtn.classList.toggle("is-listening", listening);
      micBtn.setAttribute("aria-pressed", String(listening));
    }
    const lblEl = document.getElementById(lblId);
    if (lblEl) lblEl.textContent = label;
  }
}

async function toggleBotMic() {
  if (botListening) {
    stopBotMic();
    return;
  }

  const SpeechRec = /** @type {any} */ (window).SpeechRecognition || /** @type {any} */ (window).webkitSpeechRecognition;
  if (SpeechRec) {
    try {
      const rec = new SpeechRec();
      botRecognition = rec;
      rec.lang = TTS_LANG[state.language] || "en-IN";
      rec.interimResults = false;
      rec.maxAlternatives = 1;
      setBotMicUi(true);
      rec.onresult = (event) => {
        const transcript = event.results && event.results[0] && event.results[0][0]
          ? event.results[0][0].transcript
          : "";
        setBotMicUi(false);
        if (transcript.trim()) {
          handleBotUserText(transcript.trim());
        }
      };
      rec.onerror = () => {
        setBotMicUi(false);
        startBotFallbackRecorder();
      };
      rec.onend = () => {
        setBotMicUi(false);
      };
      rec.start();
      return;
    } catch (err) {
      setBotMicUi(false);
    }
  }
  await startBotFallbackRecorder();
}

async function startBotFallbackRecorder() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || typeof MediaRecorder === "undefined") {
    addBotBubble("bot", "Microphone is unavailable here. Please type your question below or tap one of the quick buttons above.");
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const mime = pickRecordingMime();
    const recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
    botMediaRecorder = recorder;
    botAudioChunks = [];
    setBotMicUi(true);
    recorder.addEventListener("dataavailable", (e) => {
      if (e.data && e.data.size > 0) botAudioChunks.push(e.data);
    });
    recorder.addEventListener("stop", async () => {
      stream.getTracks().forEach((t) => t.stop());
      setBotMicUi(false);
      const blob = new Blob(botAudioChunks, { type: recorder.mimeType || "audio/webm" });
      if (!blob.size) return;
      const form = new FormData();
      form.append("file", blob, "helper-voice.webm");
      form.append("language", state.language);
      try {
        const res = await api("/api/stt", { method: "POST", body: form, timeout: 45000 });
        if (res.transcript) {
          handleBotUserText(res.transcript);
        }
      } catch (err) {
        addBotBubble("bot", "I could not hear that clearly. Please try again or type below.");
      }
    });
    recorder.start();
    window.setTimeout(() => {
      if (botMediaRecorder && botMediaRecorder.state === "recording") {
        botMediaRecorder.stop();
      }
    }, 8000);
  } catch (err) {
    setBotMicUi(false);
    addBotBubble("bot", "Please allow microphone permission in your browser, or tap a quick button above.");
  }
}

function stopBotMic() {
  if (botRecognition) {
    try {
      botRecognition.stop();
    } catch (e) {}
    botRecognition = null;
  }
  if (botMediaRecorder && botMediaRecorder.state === "recording") {
    try {
      botMediaRecorder.stop();
    } catch (e) {}
  }
  setBotMicUi(false);
}

/**
 * @param {string} text
 */
async function botSpeakAnswer(text) {
  const autoSpeak = document.getElementById("voice-bot-autospeak");
  if (autoSpeak && !/** @type {HTMLInputElement} */ (autoSpeak).checked) return;
  try {
    const tts = await api("/api/tts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: text.slice(0, 600), language: state.language, speaker: "Kore", pace: 0.95 }),
      timeout: 30000,
    });
    if (tts.audio_base64 && !tts.is_mock) {
      playBase64Audio(tts.audio_base64, tts.mime_type || "audio/wav");
      return;
    }
  } catch (err) {
    /* Fall back cleanly to browser voice */
  }
  if ("speechSynthesis" in window) {
    speakText(text, state.language);
  }
}

/**
 * @param {string} intent
 */
async function handleBotIntent(intent) {
  if (intent === "aid") {
    setPage("legal-aid", true);
    const preset = document.getElementById("aid-pune-preset");
    if (preset) preset.click();
    const reply = uiText(
      "botReplyAid",
      "I opened Free Legal Aid for you. Call 15100 anytime for free government legal assistance."
    );
    addBotBubble("bot", reply);
    botSpeakAnswer(reply);
    return;
  }
  if (intent === "call") {
    const reply = uiText("botReplyCall", "The free NALSA Legal Aid helpline number is 15100.");
    addBotBubble("bot", reply);
    botSpeakAnswer(reply);
    return;
  }
  if (intent === "upload") {
    setPage("workspace", true);
    setInputMode("upload");
    window.setTimeout(() => byId("workspace").scrollIntoView({ behavior: "smooth", block: "start" }), 120);
    const reply = uiText(
      "botReplyUpload",
      "I opened the Photo and PDF upload area for you. Pick your files, then press Explain This Notice."
    );
    addBotBubble("bot", reply);
    botSpeakAnswer(reply);
    return;
  }
  if (intent === "deadline") {
    if (state.analysis && state.analysis.deadlines && state.analysis.deadlines.length) {
      const d = state.analysis.deadlines[0];
      const reply = (d.label || uiText("deadlineHeading", "Deadline")) + ": " + d.date_display + " (" + d.days_remaining + ")";
      addBotBubble("bot", reply);
      botSpeakAnswer(reply);
    } else {
      const reply = uiText(
        "botReplyNeedNotice",
        "Please upload or paste your legal notice first, or click one of the sample buttons at the top."
      );
      addBotBubble("bot", reply);
      botSpeakAnswer(reply);
    }
    return;
  }
  if (intent === "explain") {
    if (state.analysis) {
      const reply = state.analysis.summary_body;
      addBotBubble("bot", reply);
      botSpeakAnswer(reply);
    } else {
      setPage("workspace", true);
      const reply = uiText(
        "botReplyNeedNotice",
        "Please upload or paste your legal notice first, or click one of the sample buttons at the top."
      );
      addBotBubble("bot", reply);
      botSpeakAnswer(reply);
    }
  }
}

/**
 * @param {string} question
 */
async function handleBotUserText(question) {
  addBotBubble("user", question);
  const lower = question.toLowerCase();

  if (lower.includes("legal aid") || lower.includes("15100") || lower.includes("dlsa") || lower.includes("free lawyer") || lower.includes("मदत") || lower.includes("मदद")) {
    await handleBotIntent("aid");
    return;
  }
  if (lower.includes("upload") || lower.includes("photo") || lower.includes("camera") || lower.includes("फोटो")) {
    await handleBotIntent("upload");
    return;
  }
  if ((lower.includes("deadline") || lower.includes("last date") || lower.includes("तारीख")) && state.analysis) {
    await handleBotIntent("deadline");
    return;
  }

  const noticeText = state.analysis
    ? state.analysis.original_text
    : "Citizen inquiry on BRIEFCASE legal aid portal: " + question;
  const noticeType = state.analysis ? state.analysis.notice_type : "generic";
  const summaryBody = state.analysis
    ? state.analysis.summary_body
    : "The user has not uploaded a document yet and is asking a general question about Indian legal notices or how to use BRIEFCASE.";

  const thinking = addBotBubble("bot", uiText("thinkingText", "Thinking…"));
  try {
    const res = await api("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question,
        notice_text: noticeText,
        language: state.language,
        notice_type: noticeType,
        summary_body: summaryBody,
      }),
      timeout: 45000,
    });
    thinking.textContent = res.answer;
    botSpeakAnswer(res.answer);
  } catch (err) {
    thinking.textContent = "Please call free legal aid helpline 15100 or upload your notice on the main screen so I can help.";
  }
}

/* --------------------------------------------------------------------------
   Smart Personal Deadline Reminders, Point Highlighter & Personalised Guide
   -------------------------------------------------------------------------- */

const REMINDERS_KEY = "briefcase.reminders";

/**
 * @returns {Array<{ id: string, title: string, date: string, dateDisplay: string, createdAt: string }>}
 */
function readReminders() {
  try {
    const raw = readStorage(REMINDERS_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed : [];
  } catch (err) {
    return [];
  }
}

/**
 * @param {Array<any>} list
 */
function writeReminders(list) {
  writeStorage(REMINDERS_KEY, JSON.stringify(list.slice(0, 20)));
}

function playReminderChime() {
  try {
    const Ctx = window.AudioContext || /** @type {any} */ (window).webkitAudioContext;
    if (!Ctx) return;
    const ctx = new Ctx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(587.33, ctx.currentTime);
    osc.frequency.setValueAtTime(880, ctx.currentTime + 0.14);
    gain.gain.setValueAtTime(0.08, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.45);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.46);
  } catch (err) {
    /* AudioContext may be blocked until user gesture */
  }
}

function sendBrowserAlert(title, body) {
  playReminderChime();
  if ("Notification" in window && Notification.permission === "granted") {
    try {
      new Notification(title, { body });
    } catch (err) {
      /* Ignore notification error */
    }
  }
}

function bindSmartReminders() {
  const enableBtn = document.getElementById("enable-smart-reminder");
  const testBtn = document.getElementById("test-smart-reminder");
  const bannerRead = document.getElementById("banner-read-reminder");
  const bannerDismiss = document.getElementById("banner-dismiss-reminder");

  if (enableBtn) {
    enableBtn.addEventListener("click", async () => {
      if (!state.analysis || !(state.analysis.deadlines || []).length) {
        showToast("Decode a notice with a deadline first.", "info");
        return;
      }
      if ("Notification" in window && Notification.permission === "default") {
        try {
          await Notification.requestPermission();
        } catch (err) {}
      }
      const d = state.analysis.deadlines[0];
      const list = readReminders();
      const id = state.analysis.notice_type + ":" + d.date;
      if (!list.some((r) => r.id === id)) {
        list.unshift({
          id,
          title: state.analysis.notice_type_label,
          date: d.date,
          dateDisplay: d.date_display || d.date,
          createdAt: new Date().toISOString(),
        });
        writeReminders(list);
      }
      setText(
        "smart-reminder-status",
        "Smart reminder saved for " + (d.date_display || d.date) + " (alerts at 7d, 3d, 1d & due day)."
      );
      renderSavedReminders();
      checkDueReminders();
      sendBrowserAlert("BRIEFCASE Smart Reminder Set", state.analysis.notice_type_label + " due " + (d.date_display || d.date));
      showToast("Personal deadline reminder saved!", "success");
    });
  }

  if (testBtn) {
    testBtn.addEventListener("click", async () => {
      if ("Notification" in window && Notification.permission === "default") {
        try {
          await Notification.requestPermission();
        } catch (err) {}
      }
      const d = state.analysis && state.analysis.deadlines && state.analysis.deadlines[0];
      const msg = d
        ? "Reminder: Your reply deadline for " + state.analysis.notice_type_label + " is " + (d.date_display || d.date) + "."
        : "Reminder: Check your legal notice reply deadline and call 15100 if you need help.";
      sendBrowserAlert("BRIEFCASE Deadline Alert", msg);
      showToast(msg, "info");
      if ("speechSynthesis" in window) speakText(msg, state.language);
    });
  }

  if (bannerRead) {
    bannerRead.addEventListener("click", () => {
      const text = byId("smart-reminder-banner-text").textContent || "";
      if (text) speakText(text, state.language);
    });
  }
  if (bannerDismiss) {
    bannerDismiss.addEventListener("click", () => {
      show("smart-reminder-banner", false);
    });
  }
  renderSavedReminders();
}

function renderSavedReminders() {
  const container = document.getElementById("saved-reminders-list");
  if (!container) return;
  container.textContent = "";
  const list = readReminders();
  for (const item of list) {
    const row = el("div", "saved-reminder-row");
    const info = el("span", "", "⏰ " + item.title + " — Due " + item.dateDisplay);
    const del = el("button", "button tiny", "Remove");
    del.type = "button";
    del.addEventListener("click", () => {
      writeReminders(readReminders().filter((r) => r.id !== item.id));
      renderSavedReminders();
      checkDueReminders();
    });
    row.appendChild(info);
    row.appendChild(del);
    container.appendChild(row);
  }
}

function checkDueReminders() {
  const banner = document.getElementById("smart-reminder-banner");
  if (!banner) return;
  const list = readReminders();
  if (!list.length) {
    banner.setAttribute("hidden", "");
    return;
  }
  const now = new Date();
  const urgent = list.find((item) => {
    const due = new Date(item.date + "T23:59:59");
    const diffDays = Math.ceil((due.getTime() - now.getTime()) / (1000 * 60 * 60 * 24));
    return diffDays <= 15;
  });
  if (!urgent) {
    banner.setAttribute("hidden", "");
    return;
  }
  const due = new Date(urgent.date + "T23:59:59");
  const diffDays = Math.ceil((due.getTime() - now.getTime()) / (1000 * 60 * 60 * 24));
  const when = diffDays < 0 ? "Deadline passed" : diffDays === 0 ? "Due TODAY" : diffDays + " days left";
  setText(
    "smart-reminder-banner-text",
    urgent.title + " (" + urgent.dateDisplay + ") — " + when + ". Open Reply Draft or call 15100."
  );
  banner.removeAttribute("hidden");
}

let activeHighlightFilter = "all";

function bindHighlightFilters() {
  document.querySelectorAll("[data-hl-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      activeHighlightFilter = /** @type {HTMLElement} */ (btn).dataset.hlFilter || "all";
      document.querySelectorAll("[data-hl-filter]").forEach((other) => {
        other.classList.toggle("is-active", other === btn);
      });
      if (state.analysis) {
        renderHighlightedNotice(state.analysis.original_text || "", activeHighlightFilter);
      }
    });
  });
}

/**
 * Safely highlight critical amounts, deadlines, statutes, and risks without innerHTML.
 * @param {string} text
 * @param {string} filter
 */
function renderHighlightedNotice(text, filter = "all") {
  const box = document.getElementById("highlighted-notice-box");
  if (!box) return;
  box.textContent = "";
  if (!text) return;

  const rules = [
    { kind: "money", cls: "hl-money", regex: /(?:Rs\.?|INR|₹)\s*[\d,]+(?:\.\d{1,2})?/gi },
    { kind: "deadline", cls: "hl-deadline", regex: /(?:within\s+\d+\s+days?|on\s+or\s+before\s+[^\n,.]+|\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b)/gi },
    { kind: "statute", cls: "hl-statute", regex: /(?:Section\s+\d+[A-Za-z0-9()/-]*|Negotiable\s+Instruments\s+Act(?:,\s*\d{4})?|SARFAESI\s+Act(?:,\s*\d{4})?|Transfer\s+of\s+Property\s+Act(?:,\s*\d{4})?|Consumer\s+Protection\s+Act(?:,\s*\d{4})?|CGST\s+Act(?:,\s*\d{4})?|BNSS(?:,\s*\d{4})?|Industrial\s+Disputes\s+Act(?:,\s*\d{4})?)/gi },
    { kind: "risk", cls: "hl-risk", regex: /(?:criminal\s+proceedings|eviction\s+suit|eviction|recovery\s+action|penalty|dishonour(?:ed)?|insufficient\s+funds|non-performing\s+asset|wrongful\s+termination)/gi },
  ];

  /** @type {Array<{ start: number, end: number, cls: string }>} */
  const matches = [];
  for (const rule of rules) {
    if (filter !== "all" && filter !== rule.kind) continue;
    let m;
    while ((m = rule.regex.exec(text)) !== null) {
      matches.push({ start: m.index, end: m.index + m[0].length, cls: rule.cls });
    }
  }
  matches.sort((a, b) => a.start - b.start || b.end - a.end);

  let cursor = 0;
  for (const seg of matches) {
    if (seg.start < cursor) continue;
    if (seg.start > cursor) {
      box.appendChild(document.createTextNode(text.slice(cursor, seg.start)));
    }
    const mark = document.createElement("mark");
    mark.className = seg.cls;
    mark.textContent = text.slice(seg.start, seg.end);
    box.appendChild(mark);
    cursor = seg.end;
  }
  if (cursor < text.length) {
    box.appendChild(document.createTextNode(text.slice(cursor)));
  }
}

function bindPersonalizedGuide() {
  const genBtn = document.getElementById("personalized-generate");
  const speakBtn = document.getElementById("personalized-speak");
  if (genBtn) {
    genBtn.addEventListener("click", () => loadPersonalizedGuide());
  }
  if (speakBtn) {
    speakBtn.addEventListener("click", () => {
      const first = byId("personalized-first-step").textContent || "";
      const items = Array.from(byId("personalized-plan").querySelectorAll("li"))
        .map((li) => li.textContent)
        .join(". ");
      if (first || items) speakText(first + ". " + items, state.language);
    });
  }
}

async function loadPersonalizedGuide(quiet = false) {
  if (!state.analysis) return;
  const statusEl = document.getElementById("personalized-status");
  const outEl = document.getElementById("personalized-output");
  const speakBtn = document.getElementById("personalized-speak");
  const genBtn = document.getElementById("personalized-generate");
  if (!statusEl || !outEl || !genBtn) return;

  genBtn.setAttribute("disabled", "");
  statusEl.textContent = "Preparing your personalised step-by-step guide…";

  try {
    const profile = selectById("personalized-profile").value;
    const situation = inputById("personalized-situation").value.trim();
    const res = await api("/api/guide/personalized", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        notice_type: state.analysis.notice_type,
        notice_text: state.analysis.original_text,
        summary_body: state.analysis.summary_body,
        user_profile: profile,
        user_situation: situation,
        language: state.language,
      }),
      timeout: 45000,
      quiet,
    });

    setText("personalized-first-step", res.first_step || "");
    const planList = byId("personalized-plan");
    planList.textContent = "";
    for (const step of res.action_plan || []) planList.appendChild(el("li", "", step));

    const avoidList = byId("personalized-avoid");
    avoidList.textContent = "";
    for (const item of res.avoid_list || []) avoidList.appendChild(el("li", "", item));

    const docsList = byId("personalized-docs");
    docsList.textContent = "";
    for (const doc of res.documents_needed || []) docsList.appendChild(el("li", "", doc));

    outEl.removeAttribute("hidden");
    if (speakBtn) speakBtn.removeAttribute("hidden");
    statusEl.textContent =
      (res.is_mock ? "Playbook personalised guide" : "Personalised by " + res.model) +
      " (" + res.latency_ms + " ms).";
  } catch (err) {
    const apiError = /** @type {ApiError} */ (err);
    statusEl.textContent = apiError.message || "Could not prepare personalised guide.";
  } finally {
    genBtn.removeAttribute("disabled");
  }
}

function closeMobileMenu() {
  const btn = document.getElementById("hamburger-btn");
  const drawer = document.getElementById("mobile-nav-drawer");
  if (!btn || !drawer) return;
  drawer.setAttribute("hidden", "");
  btn.setAttribute("aria-expanded", "false");
}

function bindMobileMenu() {
  const btn = document.getElementById("hamburger-btn");
  const drawer = document.getElementById("mobile-nav-drawer");
  if (!btn || !drawer) return;

  btn.addEventListener("click", () => {
    const isHidden = drawer.hasAttribute("hidden");
    if (isHidden) {
      drawer.removeAttribute("hidden");
      btn.setAttribute("aria-expanded", "true");
    } else {
      closeMobileMenu();
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !drawer.hasAttribute("hidden")) {
      closeMobileMenu();
    }
  });

  const mobileLang = document.getElementById("mobile-language-select");
  if (mobileLang) {
    mobileLang.addEventListener("change", () => {
      changeLanguage(/** @type {HTMLSelectElement} */ (mobileLang).value);
    });
  }

  const mobileText = document.getElementById("mobile-text-size");
  if (mobileText) {
    mobileText.addEventListener("click", () => {
      const desktopBtn = document.getElementById("text-size-toggle");
      if (desktopBtn) desktopBtn.click();
    });
  }

  const mobileTheme = document.getElementById("mobile-theme-btn");
  if (mobileTheme) {
    mobileTheme.addEventListener("click", () => {
      const desktopToggle = document.getElementById("theme-toggle");
      if (desktopToggle) desktopToggle.click();
    });
  }

  const mobileAccount = document.getElementById("mobile-account-btn");
  if (mobileAccount) {
    mobileAccount.addEventListener("click", () => {
      closeMobileMenu();
      const desktopAcc = document.getElementById("account-button");
      if (desktopAcc) desktopAcc.click();
    });
  }
}

/* ==========================================================================
   BRIEFCASE v2 Upgrades: Scam Check, Caregiver Brief, Nearest DLSA, 3-Step, PWA
   ========================================================================== */

/**
 * @param {string} text
 * @param {string} language
 */
async function runScamCheck(text, language) {
  const card = document.getElementById("scam-check-card");
  if (!card || !text || text.trim().length < 5) {
    if (card) card.setAttribute("hidden", "");
    return;
  }
  try {
    const res = await api("/api/scam-check", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: text.slice(0, 25000), language }),
      timeout: 15000,
      quiet: true,
    });
    card.classList.remove("risk-low", "risk-caution", "risk-high_scam_risk");
    card.classList.add("risk-" + res.risk_level);

    const badgeText =
      res.risk_level === "high_scam_risk"
        ? uiText("scamBadgeHigh", "HIGH SCAM RISK")
        : res.risk_level === "caution"
        ? uiText("scamBadgeCaution", "VERIFY CAREFULLY")
        : uiText("scamBadgeLow", "STANDARD FORMAT");
    const headline =
      res.risk_level === "high_scam_risk"
        ? uiText("scamHeadHigh", "Warning: Common Fake-Notice / Scam Signals Found")
        : res.risk_level === "caution"
        ? uiText("scamHeadCaution", "Verify Official Details Before Paying")
        : uiText("scamHeadLow", "Standard Indian Notice Format");

    setText("scam-badge", badgeText);
    setText("scam-check-headline", headline);
    setText("scam-check-summary", res.summary || "");

    const signalsList = document.getElementById("scam-signals-list");
    if (signalsList) {
      signalsList.textContent = "";
      (res.signals || []).forEach((s) => {
        const li = document.createElement("li");
        li.textContent = s;
        signalsList.appendChild(li);
      });
    }
    const stepsList = document.getElementById("scam-steps-list");
    if (stepsList) {
      stepsList.textContent = "";
      (res.verification_steps || []).forEach((s) => {
        const li = document.createElement("li");
        li.textContent = s;
        stepsList.appendChild(li);
      });
    }
    card.removeAttribute("hidden");
  } catch (err) {
    console.warn("Scam check unavailable:", err);
  }
}

function bindCaregiverShare() {
  const btn = document.getElementById("caregiver-share-btn");
  const statusEl = document.getElementById("caregiver-share-status");
  if (!btn || !statusEl) return;

  btn.addEventListener("click", async () => {
    if (!state.analysis) {
      showToast("Explain a notice first before sharing.", "error");
      return;
    }
    btn.setAttribute("disabled", "");
    try {
      const a = state.analysis;
      const deadlineDate =
        a.deadlines && a.deadlines.length ? a.deadlines[0].date_display : null;
      const urgencyLabel =
        a.urgency && a.urgency.label ? a.urgency.label : "";
      const nextSteps = Array.isArray(a.next_steps)
        ? a.next_steps.map((s) => s.title + ": " + s.detail)
        : [];
      const res = await api("/api/share/summary", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          notice_title: a.notice_type_label || "Legal Notice Brief",
          notice_type: a.notice_type || "generic",
          language: a.language || state.language,
          summary_body: a.summary_body || "",
          deadline_date: deadlineDate,
          urgency_label: urgencyLabel,
          next_steps: nextSteps,
        }),
      });
      const fullUrl = window.location.origin + res.share_url;
      statusEl.textContent = "";
      const info = document.createElement("span");
      info.textContent = "Read-only 24h link (expires " + res.expires_at + "): ";
      const anchor = document.createElement("a");
      anchor.className = "share-link-chip";
      anchor.href = fullUrl;
      anchor.target = "_blank";
      anchor.rel = "noopener";
      anchor.textContent = fullUrl;
      statusEl.appendChild(info);
      statusEl.appendChild(anchor);
      statusEl.removeAttribute("hidden");

      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(fullUrl).catch(() => {});
        showToast("24h Caregiver link copied to clipboard!", "success");
      } else {
        showToast("24h Caregiver link ready below.", "success");
      }
    } catch (err) {
      showToast(err instanceof ApiError ? err.message : "Could not create share link.", "error");
    } finally {
      btn.removeAttribute("disabled");
    }
  });
}

function bindNearestLegalAid() {
  const btn = document.getElementById("aid-nearest-btn");
  if (!btn) return;
  btn.addEventListener("click", () => {
    if (!navigator.geolocation) {
      showToast("GPS geolocation not available in this browser. Pick your state below.", "error");
      return;
    }
    btn.setAttribute("disabled", "");
    const oldText = btn.textContent;
    btn.textContent = "Locating…";
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          state.legalAidQuery = {
            type: "nearest",
            lat: pos.coords.latitude,
            lon: pos.coords.longitude,
          };
          const data = await api(
            "/api/legal-aid/nearest?lat=" +
              encodeURIComponent(String(pos.coords.latitude)) +
              "&lon=" +
              encodeURIComponent(String(pos.coords.longitude)) +
              "&language=" +
              encodeURIComponent(state.language)
          );
          renderLegalAid(data);
          show("aid-empty", false);
          show("aid-root", true);
          showToast("Showing nearest DLSA to your location.", "success");
        } catch (err) {
          showToast("Could not look up nearest DLSA.", "error");
        } finally {
          btn.removeAttribute("disabled");
          btn.textContent = oldText;
        }
      },
      () => {
        btn.removeAttribute("disabled");
        btn.textContent = oldText;
        showToast("Location permission denied. Select your state/district manually.", "error");
      },
      { enableHighAccuracy: false, timeout: 8000 }
    );
  });
}

const guidedState = {
  enabled: false,
  step: 1,
};

/**
 * @param {number} stepNum
 */
function setGuidedStep(stepNum) {
  guidedState.step = Math.max(1, Math.min(3, stepNum));
  document.querySelectorAll("[data-guided-step]").forEach((pill) => {
    const num = Number(/** @type {HTMLElement} */ (pill).dataset.guidedStep);
    pill.classList.toggle("is-active", num === guidedState.step);
  });

  const grid = document.querySelector(".workspace-grid");
  const inputPanel = document.querySelector(".input-panel");
  const resultPanel = document.querySelector(".result-panel");
  const langBox = document.querySelector(".language-field");
  const inputTabs = document.querySelector(".input-tabs");
  const submitRow = document.querySelector(".submit-row");

  if (grid) grid.classList.toggle("is-single-col", guidedState.enabled);

  if (!guidedState.enabled) {
    if (inputPanel) inputPanel.removeAttribute("hidden");
    if (resultPanel) resultPanel.removeAttribute("hidden");
    if (langBox) langBox.removeAttribute("hidden");
    if (inputTabs) inputTabs.removeAttribute("hidden");
    if (submitRow) submitRow.removeAttribute("hidden");
    return;
  }

  if (guidedState.step === 1) {
    if (inputPanel) inputPanel.removeAttribute("hidden");
    if (resultPanel) resultPanel.setAttribute("hidden", "");
    if (langBox) langBox.removeAttribute("hidden");
    if (inputTabs) inputTabs.setAttribute("hidden", "");
    if (submitRow) submitRow.setAttribute("hidden", "");
  } else if (guidedState.step === 2) {
    if (inputPanel) inputPanel.removeAttribute("hidden");
    if (resultPanel) resultPanel.setAttribute("hidden", "");
    if (langBox) langBox.setAttribute("hidden", "");
    if (inputTabs) inputTabs.removeAttribute("hidden");
    if (submitRow) submitRow.removeAttribute("hidden");
  } else {
    if (inputPanel) inputPanel.setAttribute("hidden", "");
    if (resultPanel) resultPanel.removeAttribute("hidden");
  }
}

function bindGuidedMode() {
  const toggleBtn = document.getElementById("guided-mode-toggle");
  const bar = document.getElementById("guided-step-bar");
  const prevBtn = document.getElementById("guided-prev-btn");
  const nextBtn = document.getElementById("guided-next-btn");
  if (!toggleBtn || !bar) return;

  toggleBtn.addEventListener("click", () => {
    guidedState.enabled = !guidedState.enabled;
    toggleBtn.setAttribute("aria-pressed", guidedState.enabled ? "true" : "false");
    toggleBtn.classList.toggle("is-active", guidedState.enabled);
    bar.toggleAttribute("hidden", !guidedState.enabled);
    setGuidedStep(guidedState.enabled ? (state.analysis ? 3 : 1) : 1);
  });

  document.querySelectorAll("[data-guided-step]").forEach((pill) => {
    pill.addEventListener("click", () => {
      if (!guidedState.enabled) return;
      const step = Number(/** @type {HTMLElement} */ (pill).dataset.guidedStep || "1");
      setGuidedStep(step);
    });
  });

  if (prevBtn) {
    prevBtn.addEventListener("click", () => setGuidedStep(guidedState.step - 1));
  }
  if (nextBtn) {
    nextBtn.addEventListener("click", () => setGuidedStep(guidedState.step + 1));
  }
}

function registerServiceWorker() {
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch((err) => {
      console.warn("Service worker registration skipped:", err);
    });
  }
}

/** @type {number[]} */
let briefcaseTimers = [];

function clearBriefcaseTimers() {
  for (const id of briefcaseTimers) {
    window.clearTimeout(id);
  }
  briefcaseTimers = [];
}

/**
 * Play the full-screen Briefcase unlatch + smooth opening animation.
 * - "first": starts closed over the whole viewport, unlatches, and smoothly parts open (~1.12s).
 * - "switch": glides closed smoothly, switches page underneath, then unlatches & opens (~1.22s).
 * @param {{ mode?: "first" | "switch", onMidpoint?: () => void }} [opts]
 */
function playBriefcaseOpen(opts = {}) {
  const stage = document.getElementById("briefcase-stage");
  if (!stage) {
    document.documentElement.classList.remove("briefcase-intro-pending");
    if (opts.onMidpoint) opts.onMidpoint();
    return;
  }

  const mode = opts.mode || "first";
  const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  clearBriefcaseTimers();

  if (reduced) {
    document.documentElement.classList.remove("briefcase-intro-pending");
    if (opts.onMidpoint) opts.onMidpoint();
    stage.classList.remove("is-active", "is-unlatched", "is-parted", "is-closing-glide");
    stage.setAttribute("hidden", "");
    return;
  }

  if (mode === "switch") {
    // Smoothly glide closed from edges, swap page under cover, then unlatch & open smoothly
    stage.classList.remove("is-closing-glide");
    stage.classList.add("is-active", "is-unlatched", "is-parted");
    stage.removeAttribute("hidden");
    void stage.offsetWidth;

    // Step 1: Close smoothly (~440ms)
    stage.classList.add("is-closing-glide");
    stage.classList.remove("is-parted");

    briefcaseTimers.push(
      window.setTimeout(() => {
        stage.classList.remove("is-unlatched");
        if (opts.onMidpoint) opts.onMidpoint();
      }, 430),
      window.setTimeout(() => {
        stage.classList.remove("is-closing-glide");
        stage.classList.add("is-unlatched");
      }, 520),
      window.setTimeout(() => {
        stage.classList.add("is-parted");
      }, 640),
      window.setTimeout(() => {
        stage.classList.remove("is-active", "is-unlatched", "is-parted");
        stage.setAttribute("hidden", "");
      }, 1380)
    );
    return;
  }

  // First-time open: starts cleanly closed over the whole screen, then smoothly parts open
  stage.classList.remove("is-unlatched", "is-parted", "is-closing-glide");
  stage.classList.add("is-active");
  stage.removeAttribute("hidden");
  document.documentElement.classList.remove("briefcase-intro-pending");
  void stage.offsetWidth;

  briefcaseTimers.push(
    window.setTimeout(() => {
      stage.classList.add("is-unlatched");
    }, 140),
    window.setTimeout(() => {
      stage.classList.add("is-parted");
    }, 320),
    window.setTimeout(() => {
      stage.classList.remove("is-active", "is-unlatched", "is-parted");
      stage.setAttribute("hidden", "");
    }, 1060)
  );
}

/**
 * Play the full-screen Briefcase closing & latching animation when navigating away or closing.
 * @param {() => void} [onComplete]
 */
function playBriefcaseClose(onComplete) {
  const stage = document.getElementById("briefcase-stage");
  if (!stage) {
    if (onComplete) onComplete();
    return;
  }
  clearBriefcaseTimers();

  stage.classList.add("is-active", "is-unlatched", "is-parted", "is-closing-glide");
  stage.removeAttribute("hidden");
  void stage.offsetWidth;

  briefcaseTimers.push(
    window.setTimeout(() => {
      stage.classList.remove("is-parted");
    }, 20),
    window.setTimeout(() => {
      stage.classList.remove("is-unlatched");
    }, 440),
    window.setTimeout(() => {
      stage.classList.remove("is-closing-glide");
      if (onComplete) onComplete();
    }, 720)
  );
}

function initBriefcaseAnimations() {
  const stage = document.getElementById("briefcase-stage");
  if (!stage) {
    document.documentElement.classList.remove("briefcase-intro-pending");
    return;
  }

  // Tap overlay anytime to dismiss immediately if needed
  stage.addEventListener("click", () => {
    clearBriefcaseTimers();
    document.documentElement.classList.remove("briefcase-intro-pending");
    stage.classList.remove("is-active", "is-unlatched", "is-parted", "is-closing-glide");
    stage.setAttribute("hidden", "");
  });

  // Play the full-screen briefcase opening animation ONLY on initial website open
  let alreadyOpened = false;
  try {
    alreadyOpened = window.sessionStorage.getItem("briefcase_intro_seen") === "1";
    if (!alreadyOpened) {
      window.sessionStorage.setItem("briefcase_intro_seen", "1");
    }
  } catch {
    alreadyOpened = false;
  }
  if (!alreadyOpened || document.documentElement.classList.contains("briefcase-intro-pending")) {
    playBriefcaseOpen({ mode: "first" });
  } else {
    document.documentElement.classList.remove("briefcase-intro-pending");
  }
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init);
} else {
  init();
}
