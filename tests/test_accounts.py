"""Tests for the security helpers that guard accounts and stored documents.

These run without Postgres or Redis. They cover the parts where a quiet bug
would leak data: phone normalisation, keyed lookup hashes, encryption round
trips, OTP comparison, and the in-memory rate-limit fallback.
"""

from __future__ import annotations

import unittest

from server.security import (
    EncryptionUnavailable,
    decrypt_bytes,
    decrypt_text,
    encrypt_bytes,
    encrypt_text,
    generate_otp,
    generate_session_token,
    hash_otp,
    hash_session_token,
    mask_phone,
    normalize_phone,
    otp_matches,
    phone_hash,
)
from server.services.ratelimit import MemoryRateLimiter


class PhoneTests(unittest.TestCase):
    def test_normalises_common_indian_formats(self) -> None:
        expected = "+919876543210"
        for raw in (
            "9876543210",
            "09876543210",
            "919876543210",
            "+91 98765 43210",
            "+91-98765-43210",
        ):
            with self.subTest(raw=raw):
                self.assertEqual(normalize_phone(raw), expected)

    def test_rejects_landlines_and_short_numbers(self) -> None:
        for raw in ("12345", "02212345678", "5876543210", ""):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    normalize_phone(raw)

    def test_masks_all_but_the_last_four_digits(self) -> None:
        self.assertEqual(mask_phone("+919876543210"), "+91 ******3210")
        self.assertNotIn("987654", mask_phone("+919876543210"))

    def test_lookup_hash_is_stable_and_not_the_number(self) -> None:
        digest = phone_hash("+919876543210")
        self.assertEqual(digest, phone_hash("+919876543210"))
        self.assertNotEqual(digest, phone_hash("+919876543211"))
        self.assertNotIn("9876543210", digest)
        self.assertEqual(len(digest), 64)


class EncryptionTests(unittest.TestCase):
    def test_text_round_trip(self) -> None:
        secret = "Notice for Asha Devi, ₹1,85,000, due 16/12/2026"
        token = encrypt_text(secret)
        self.assertNotIn("Asha", token)
        self.assertEqual(decrypt_text(token), secret)

    def test_bytes_round_trip_and_corruption(self) -> None:
        payload = b"%PDF-1.7\nprivate notice body"
        token = encrypt_bytes(payload)
        self.assertNotEqual(token, payload)
        self.assertEqual(decrypt_bytes(token), payload)
        with self.assertRaises(EncryptionUnavailable):
            decrypt_bytes(b"not-a-fernet-token")

    def test_empty_or_wrong_text_decrypts_to_empty_string(self) -> None:
        self.assertEqual(decrypt_text(None), "")
        self.assertEqual(decrypt_text("not-a-token"), "")

    def test_encrypting_twice_gives_different_ciphertext(self) -> None:
        self.assertNotEqual(encrypt_text("same"), encrypt_text("same"))


class OtpAndSessionTests(unittest.TestCase):
    def test_generated_otp_is_six_digits(self) -> None:
        for _ in range(20):
            code = generate_otp()
            self.assertEqual(len(code), 6)
            self.assertTrue(code.isdigit())

    def test_otp_hash_is_bound_to_the_phone(self) -> None:
        phone_a = phone_hash("+919876543210")
        phone_b = phone_hash("+919876543211")
        stored = hash_otp(phone_a, "123456")
        self.assertTrue(otp_matches(phone_a, "123456", stored))
        self.assertFalse(otp_matches(phone_a, "654321", stored))
        self.assertFalse(otp_matches(phone_b, "123456", stored))

    def test_session_tokens_are_unique_and_hashed(self) -> None:
        first = generate_session_token()
        second = generate_session_token()
        self.assertNotEqual(first, second)
        self.assertNotEqual(hash_session_token(first), first)
        self.assertEqual(hash_session_token(first), hash_session_token(first))


class MemoryRateLimiterTests(unittest.TestCase):
    def test_allows_the_limit_then_blocks(self) -> None:
        limiter = MemoryRateLimiter()
        for _ in range(3):
            self.assertTrue(limiter.check("client", 3, 60).allowed)
        blocked = limiter.check("client", 3, 60)
        self.assertFalse(blocked.allowed)
        self.assertGreaterEqual(blocked.retry_after, 1)

    def test_separate_keys_have_separate_budgets(self) -> None:
        limiter = MemoryRateLimiter()
        self.assertTrue(limiter.check("a", 1, 60).allowed)
        self.assertFalse(limiter.check("a", 1, 60).allowed)
        self.assertTrue(limiter.check("b", 1, 60).allowed)


if __name__ == "__main__":
    unittest.main()
