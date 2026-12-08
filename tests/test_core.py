"""Fast, dependency-free regression tests for NyayaDost's core.

Run from the project root:

    ./venv/bin/python -m unittest discover -s tests -v

The tests exercise the deterministic rulebook, locale catalogs, PDF parser,
NyayaGuide content, and legal-aid lookup. They do not need a running server or
a Gemini API key.
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from server.errors import DocumentError
from server.services.content import (
    find_legal_aid,
    get_guide,
    get_legal_aid_options,
    get_samples,
)
from server.services.document_parser import parse_pdf_bytes
from server.services.localization import NOTICE_IDS, get_locale_store
from server.services.gemini_service import GeminiService
from server.services.simplifier import analyze_notice, extract_amount

ROOT = Path(__file__).resolve().parent.parent
FIXTURE_PDF = ROOT / "tests" / "fixtures" / "sample_notice.pdf"
DOWNLOADABLE_SAMPLES = {
    "cheque-bounce-notice.pdf": "cheque_bounce",
    "rent-eviction-notice.pdf": "rent_eviction",
}
LANGUAGES = ("en", "hi", "mr", "gu", "ta", "te", "bn")
PLACEHOLDER = re.compile(r"\{[a-z_]+\}")


class LocaleCatalogTests(unittest.TestCase):
    def test_every_locale_has_the_same_schema(self) -> None:
        store = get_locale_store()
        self.assertEqual(set(store.locales), set(LANGUAGES))
        for code in LANGUAGES:
            with self.subTest(language=code):
                locale = store.get(code)
                labels = store.labels(code)
                self.assertTrue(locale["labels"])
                self.assertTrue(locale["glossary"])
                self.assertEqual(set(locale["notices"]), set(NOTICE_IDS))
                self.assertGreaterEqual(len(locale["common_steps"]), 5)
                for key in (
                    "summary",
                    "deadlines",
                    "steps",
                    "audio",
                    "original",
                    "glossary",
                    "reply",
                    "disclaimer",
                ):
                    self.assertTrue(labels.get(key), f"missing label {key}")

    def test_sample_notices_cover_every_notice_type(self) -> None:
        samples = get_samples()
        self.assertGreaterEqual(len(samples), 9)
        self.assertEqual({sample.notice_type for sample in samples}, set(NOTICE_IDS))
        for sample in samples:
            with self.subTest(sample=sample.id):
                self.assertGreater(len(sample.text), 200)
                self.assertNotIn("{{", sample.text)


class RulebookTests(unittest.TestCase):
    def test_every_sample_in_every_language(self) -> None:
        for language in LANGUAGES:
            for sample in get_samples():
                with self.subTest(language=language, sample=sample.id):
                    result = analyze_notice(
                        text=sample.text,
                        language=language,
                        source_name=sample.title,
                    )
                    self.assertEqual(result.language, language)
                    self.assertTrue(result.summary_body)
                    self.assertTrue(result.tts_text)
                    self.assertTrue(result.disclaimer)
                    self.assertGreaterEqual(len(result.steps), 5)
                    self.assertTrue(result.deadlines)
                    self.assertTrue(result.facts)
                    self.assertTrue(result.glossary)
                    self.assertTrue(result.reply.template)
                    for text in (
                        result.summary_body,
                        result.tts_text,
                        result.reply.template,
                        result.reply.note,
                        result.reply.subject,
                        result.disclaimer,
                    ):
                        self.assertIsNone(PLACEHOLDER.search(text), text[:160])

    def test_amount_extraction_handles_pdf_line_wraps(self) -> None:
        self.assertEqual(extract_amount("Rs. 1,85,000"), "₹1,85,000")
        self.assertEqual(extract_amount("Rs. 1,85,0\n00 drawn"), "₹1,85,000")
        self.assertEqual(extract_amount("Rs. 1,85,000 15 days"), "₹1,85,000")
        self.assertEqual(extract_amount("INR 2500.50"), "₹2,500.50")
        self.assertIsNone(extract_amount("No amount is stated here."))

    def test_image_source_is_labelled_hybrid(self) -> None:
        sample = get_samples()[0]
        image = analyze_notice(sample.text, "en", sample.title, source_kind="image")
        self.assertEqual(image.mode, "hybrid")
        self.assertEqual(image.source.kind, "image")

        pasted = analyze_notice(sample.text, "en", sample.title)
        self.assertEqual(pasted.mode, "offline")

    def test_analysis_is_deterministic_for_same_input(self) -> None:
        sample = get_samples()[0]
        first = analyze_notice(sample.text, "en", sample.title)
        second = analyze_notice(sample.text, "en", sample.title)
        self.assertEqual(first.notice_type, second.notice_type)
        self.assertEqual(first.summary_body, second.summary_body)
        self.assertEqual(
            [(item.date, item.days_remaining) for item in first.deadlines],
            [(item.date, item.days_remaining) for item in second.deadlines],
        )
        self.assertNotEqual(first.analysis_id, second.analysis_id)


class PdfParserTests(unittest.TestCase):
    def test_reads_a_text_pdf_without_writing_it_to_disk(self) -> None:
        self.assertTrue(FIXTURE_PDF.exists(), "run the fixture generator first")
        parsed = parse_pdf_bytes(FIXTURE_PDF.read_bytes(), "sample_notice.pdf")
        self.assertEqual(parsed.pages, 1)
        self.assertGreater(parsed.characters, 500)
        self.assertIn("Section 138", parsed.text)
        self.assertEqual(extract_amount(parsed.text), "₹1,85,000")
        self.assertNotIn("{{", parsed.text)

    def test_rejects_an_empty_file(self) -> None:
        with self.assertRaises(DocumentError) as raised:
            parse_pdf_bytes(b"", "empty.pdf")
        self.assertEqual(raised.exception.code, "empty_file")

    def test_rejects_a_non_pdf(self) -> None:
        with self.assertRaises(DocumentError) as raised:
            parse_pdf_bytes(b"this is plain text, not a PDF", "notice.txt")
        self.assertEqual(raised.exception.code, "not_pdf")

    def test_rejects_a_damaged_pdf(self) -> None:
        with self.assertRaises(DocumentError) as raised:
            parse_pdf_bytes(b"%PDF-1.7\nnot a real pdf\n", "damaged.pdf")
        self.assertIn(
            raised.exception.code,
            {"pdf_unreadable", "pdf_no_pages", "pdf_scanned"},
        )


class DownloadableSampleTests(unittest.TestCase):
    def test_downloadable_samples_are_valid_and_classified(self) -> None:
        for filename, notice_type in DOWNLOADABLE_SAMPLES.items():
            with self.subTest(sample=filename):
                path = ROOT / "static" / "samples" / filename
                self.assertTrue(path.exists(), f"missing {path}")
                parsed = parse_pdf_bytes(path.read_bytes(), filename)
                self.assertGreaterEqual(parsed.pages, 1)
                self.assertGreater(parsed.characters, 500)
                self.assertNotIn("{{", parsed.text)
                result = analyze_notice(parsed.text, "en", filename)
                self.assertEqual(result.notice_type, notice_type)
                self.assertTrue(result.deadlines)


class GuideAndLegalAidTests(unittest.TestCase):
    def test_every_guide_in_every_language(self) -> None:
        for language in LANGUAGES:
            for notice_type in NOTICE_IDS:
                with self.subTest(language=language, notice_type=notice_type):
                    guide = get_guide(notice_type, language)
                    self.assertEqual(guide.language, language)
                    self.assertTrue(guide.title)
                    self.assertTrue(guide.overview)
                    self.assertTrue(guide.native_summary)
                    self.assertTrue(guide.steps)
                    self.assertTrue(guide.documents)
                    self.assertTrue(guide.timeline)
                    self.assertTrue(guide.disclaimer)
                    self.assertIsNone(
                        PLACEHOLDER.search(guide.native_summary),
                        guide.native_summary[:160],
                    )

    def test_legal_aid_directory_and_lookup(self) -> None:
        options = get_legal_aid_options()
        self.assertGreaterEqual(len(options.states), 30)
        self.assertTrue(options.helpline)
        self.assertTrue(options.website)
        maharashtra = next(
            state for state in options.states if state.name == "Maharashtra"
        )
        self.assertIn("Pune", {district.name for district in maharashtra.districts})

        matched = find_legal_aid("Maharashtra", "Pune")
        self.assertTrue(matched.matched)
        self.assertIn("Pune", matched.dlsa_name)
        self.assertEqual(matched.helpline, "15100")
        self.assertTrue(matched.eligibility)
        self.assertTrue(matched.application_steps)

        approximate = find_legal_aid("Maharashtra", "A Made Up District")
        self.assertFalse(approximate.matched)
        self.assertIn("15100", approximate.note)


class GeminiRequestTests(unittest.TestCase):
    def test_bcp47_codes_keep_canonical_casing(self) -> None:
        self.assertEqual(GeminiService._gemini_code("en-IN"), "en-IN")
        self.assertEqual(GeminiService._gemini_code("hi_in"), "hi-IN")
        self.assertEqual(GeminiService._gemini_code("auto"), "auto")
        self.assertEqual(GeminiService._gemini_code("en"), "en-IN")
        self.assertEqual(GeminiService._gemini_code("not-a-language"), "en-IN")

    def test_voice_falls_back_to_a_known_gemini_voice(self) -> None:
        self.assertEqual(GeminiService._resolve_voice("kore"), "Kore")
        self.assertEqual(GeminiService._resolve_voice("shubh"), "Kore")

    def test_tts_text_is_cut_on_a_sentence_boundary(self) -> None:
        text = "First sentence. Second sentence is much longer than the limit."
        self.assertEqual(
            GeminiService._cut_at_sentence(text, 20), "First sentence."
        )


class GeminiModelFallbackTests(unittest.TestCase):
    """A busy primary model must fall through to the lighter fallback."""

    class _FakeClient:
        def __init__(self, failing_models: set[str]) -> None:
            self.interactions = self
            self.calls: list[str] = []
            self.failing_models = failing_models

        def create(self, *, model: str, **kwargs: object) -> dict[str, str]:
            self.calls.append(model)
            if model in self.failing_models:
                raise RuntimeError("503 high demand")
            return {"model": model}

    def setUp(self) -> None:
        self.service = GeminiService()
        self.fallback = self.service.settings.gemini_fallback_models[0]

    def test_busy_primary_falls_back(self) -> None:
        client = self._FakeClient({"primary"})
        result = self.service._create(client, model="primary", input="hi")
        self.assertEqual(client.calls, ["primary", self.fallback])
        self.assertEqual(result, {"model": self.fallback})

    def test_healthy_primary_is_not_retried(self) -> None:
        client = self._FakeClient(set())
        result = self.service._create(client, model="primary", input="hi")
        self.assertEqual(client.calls, ["primary"])
        self.assertEqual(result, {"model": "primary"})

    def test_all_models_failing_raises_the_last_error(self) -> None:
        failing = {"primary", *self.service.settings.gemini_fallback_models}
        client = self._FakeClient(failing)
        with self.assertRaises(RuntimeError):
            self.service._create(client, model="primary", input="hi")

    def test_a_recently_failed_model_is_tried_last(self) -> None:
        client = self._FakeClient({"primary"})
        self.service._create(client, model="primary", input="hi")
        client.calls.clear()
        result = self.service._create(client, model="primary", input="hi")
        self.assertEqual(client.calls, [self.fallback])
        self.assertEqual(result, {"model": self.fallback})


class GeminiOfflineFallbackTests(unittest.TestCase):
    """Without a key, every Gemini call must return a labelled fallback."""

    def setUp(self) -> None:
        self.service = GeminiService()
        if self.service.settings.gemini_configured:
            self.skipTest("GEMINI_API_KEY is set; offline fallbacks are not in use")

    def test_translation_is_labelled_as_offline(self) -> None:
        result = self.service.translate("legal notice payment", "hi")
        self.assertTrue(result.is_mock)
        self.assertEqual(result.mode, "offline")
        self.assertEqual(result.provider, "offline-phrasebook")
        self.assertIsNotNone(result.warning)

    def test_speech_returns_a_playable_wav(self) -> None:
        result = self.service.text_to_speech("This is a test.", "en")
        self.assertTrue(result.is_mock)
        self.assertEqual(result.mime_type, "audio/wav")
        self.assertGreater(len(result.audio), 44)
        self.assertEqual(result.audio[:4], b"RIFF")

    def test_photo_upload_explains_that_a_key_is_needed(self) -> None:
        from server.errors import AppError

        with self.assertRaises(AppError) as caught:
            self.service.analyze_image(b"\xff\xd8\xff\xd9", "image/jpeg", "en")
        self.assertEqual(caught.exception.code, "vision_not_configured")
        self.assertEqual(caught.exception.status_code, 503)


class SuitcaseExtensionTests(unittest.TestCase):
    def _offline_settings(self):
        from dataclasses import replace
        from server.config import get_settings

        return replace(
            get_settings(),
            gemini_api_key="",
            google_cloud_vision_api_key="",
        )

    def test_cloud_vision_fallback_builds_normalized_blocks(self) -> None:
        from server.services.vision_service import CloudVisionService

        svc = CloudVisionService(settings=self._offline_settings())
        result = svc.detect_blocks(
            b"\xff\xd8\xff\xd9",
            fallback_text="LEGAL NOTICE\nSection 138 NI Act\nPay Rs. 75,000 within 15 days",
        )
        self.assertTrue(result.is_mock)
        self.assertFalse(result.configured)
        self.assertEqual(len(result.blocks), 3)
        for block in result.blocks:
            self.assertGreaterEqual(block.x, 0.0)
            self.assertLessEqual(block.x + block.width, 1.0)
            self.assertGreaterEqual(block.y, 0.0)
            self.assertLessEqual(block.y + block.height, 1.0)

    def test_offline_qa_reply_and_live_token_fallbacks(self) -> None:
        svc = GeminiService(settings=self._offline_settings())

        qa = svc.ask_about_notice(
            question="What happens if I miss the 15-day deadline?",
            notice_text="Legal notice under Section 138 for Rs. 50,000 within 15 days.",
            language="mr",
            notice_type="cheque_bounce",
            summary_body="Cheque bounce demand for Rs. 50,000.",
        )
        self.assertTrue(qa.is_mock)
        self.assertEqual(qa.mode, "offline")
        self.assertIn("15100", qa.answer)
        self.assertEqual(len(qa.suggested_actions), 3)

        draft = svc.customize_reply(
            notice_type="cheque_bounce",
            base_template="To [Sender],\nFrom [Your Name]\nWithout prejudice.",
            user_facts="Paid Rs. 20,000 via UPI on 10 Nov.",
            sender_name="ABC Finance",
            recipient_name="Rahul Sharma",
            language="en",
        )
        self.assertTrue(draft.is_mock)
        self.assertIn("ABC Finance", draft.customized_reply)
        self.assertIn("Rahul Sharma", draft.customized_reply)
        self.assertIn("Paid Rs. 20,000", draft.customized_reply)

        token = svc.create_live_token(language="hi", notice_summary="Test notice")
        self.assertTrue(token.is_mock)
        self.assertIsNone(token.token)
        self.assertEqual(token.mode, "offline")

        pguide = svc.personalized_guide(
            notice_type="cheque_bounce",
            notice_text="Section 138 notice for Rs. 50,000 within 15 days.",
            summary_body="Cheque bounce notice.",
            user_profile="senior_citizen",
            user_situation="Already paid Rs. 20,000 via UPI",
            language="mr",
        )
        self.assertTrue(pguide.is_mock)
        self.assertEqual(pguide.mode, "offline")
        self.assertTrue(pguide.first_step)
        self.assertTrue(pguide.action_plan)
        self.assertTrue(pguide.avoid_list)
        self.assertTrue(pguide.documents_needed)

    def test_v2_notices_scam_check_nearest_dlsa_and_share(self) -> None:
        from server.services.content import find_nearest_legal_aid
        from server.services.scam_check import check_notice_authenticity
        from server.services.share_store import create_share_summary, get_share_summary

        challan = analyze_notice(
            text="Traffic e-Challan Notice: Vehicle MH12AB1234 Lok Adalat notice under Motor Vehicles Act. Pay Rs. 2,000 within 15 days.",
            language="mr",
        )
        self.assertEqual(challan.notice_type, "traffic_challan")

        municipal = analyze_notice(
            text="Pune Municipal Corporation Unauthorized Construction Notice under MMC Act Section 260. Reply within 7 days.",
            language="en",
        )
        self.assertEqual(municipal.notice_type, "municipal_civic")

        cyber = analyze_notice(
            text="Cyber Cell Lien Notice: Bank account frozen under CrPC Section 91 / IT Act via NCRP 1930 complaint. Disputed lien Rs. 18,500.",
            language="hi",
        )
        self.assertEqual(cyber.notice_type, "cyber_dispute")

        scam = check_notice_authenticity(
            "Digital arrest warrant by CBI for FedEx drugs parcel. Pay Rs. 45,000 via UPI within 2 hours.",
            "en",
        )
        self.assertEqual(scam.risk_level, "high_scam_risk")
        self.assertTrue(scam.signals)

        nearest = find_nearest_legal_aid(18.5204, 73.8567, "mr")
        self.assertTrue(nearest.matched)
        self.assertEqual(nearest.district, "Pune")
        self.assertIn("Shivajinagar", nearest.address)
        self.assertIn("जिल्हा विधी", nearest.dlsa_name)

        scam_mr = check_notice_authenticity("Pay Rs 5000 via UPI urgently.", "mr")
        self.assertIn("फसवणूक", scam_mr.summary + " ".join(scam_mr.verification_steps))

        brief = create_share_summary(
            notice_title="PMC Notice",
            notice_type="municipal_civic",
            language="en",
            summary_body="Show cause notice within 7 days.",
            deadline_date="20 Dec 2026",
            urgency_label="Urgent",
            next_steps=["Visit ward office"],
        )
        loaded = get_share_summary(brief.token)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.notice_title, "PMC Notice")

    def test_gemini_live_translation_cache_hits_once(self) -> None:
        from dataclasses import replace

        svc = GeminiService(
            settings=replace(self._offline_settings(), gemini_api_key="test-key")
        )
        calls = {"count": 0}

        class FakeInteraction:
            output_text = "नमस्ते भाडेकरू नोटिस"

        class FakeInteractions:
            def create(self, **kwargs):
                calls["count"] += 1
                return FakeInteraction()

        class FakeClient:
            interactions = FakeInteractions()

        svc._client = FakeClient()
        first = svc.translate("Hello tenant notice", "mr")
        second = svc.translate("Hello tenant notice", "mr")
        self.assertEqual(first.text, "नमस्ते भाडेकरू नोटिस")
        self.assertEqual(second.text, "नमस्ते भाडेकरू नोटिस")
        self.assertEqual(calls["count"], 1)


class ContentFileTests(unittest.TestCase):
    def test_json_data_files_are_valid(self) -> None:
        data_dir = ROOT / "server" / "data"
        for name in ("samples.json", "guides.json", "legal_aid.json"):
            with self.subTest(file=name):
                payload = json.loads((data_dir / name).read_text(encoding="utf-8"))
                self.assertTrue(payload)

    def test_locale_json_files_are_valid(self) -> None:
        locale_dir = ROOT / "server" / "data" / "locales"
        for language in LANGUAGES:
            with self.subTest(language=language):
                payload = json.loads(
                    (locale_dir / f"{language}.json").read_text(encoding="utf-8")
                )
                self.assertIsInstance(payload, dict)
                self.assertIn("notices", payload)


if __name__ == "__main__":
    unittest.main()
