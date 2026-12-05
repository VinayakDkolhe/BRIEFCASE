#!/usr/bin/env python3
"""Safely write a Gemini API key into the local .env file.

    ./venv/bin/python scripts/set_gemini_key.py

The key is read with a hidden prompt, so it does not appear in the terminal,
shell history, or process arguments. The .env file is gitignored.
"""

from __future__ import annotations

import sys
from getpass import getpass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"
EXAMPLE_PATH = ROOT / ".env.example"


def main() -> int:
    if not ENV_PATH.exists():
        if not EXAMPLE_PATH.exists():
            print("Could not find .env.example", file=sys.stderr)
            return 1
        ENV_PATH.write_text(EXAMPLE_PATH.read_text(encoding="utf-8"), encoding="utf-8")
        print("Created .env from .env.example")

    key = getpass("Paste Gemini API key (input is hidden, then press Enter): ").strip()
    if not key:
        print("No key entered. Nothing changed.", file=sys.stderr)
        return 1
    if any(character.isspace() for character in key):
        print("That key contains spaces. Copy it again without spaces.", file=sys.stderr)
        return 1
    if key.lower() in {"your_key_here", "your_api_key", "changeme"}:
        print("That is still the placeholder. Paste the real key.", file=sys.stderr)
        return 1

    lines = ENV_PATH.read_text(encoding="utf-8").splitlines()
    updated: list[str] = []
    replaced = False
    for line in lines:
        if line.startswith("GEMINI_API_KEY="):
            updated.append(f"GEMINI_API_KEY={key}")
            replaced = True
        else:
            updated.append(line)
    if not replaced:
        updated.append(f"GEMINI_API_KEY={key}")

    ENV_PATH.write_text("\n".join(updated).rstrip() + "\n", encoding="utf-8")

    print("Saved GEMINI_API_KEY to .env")
    if not key.startswith("AIza"):
        print("Note: the key does not start with 'AIza'. That is not always an error,")
        print("but re-copy it from https://aistudio.google.com/apikey if calls fail.")
    print("\nNext, check that the app can see it:")
    print("  ./venv/bin/python -c \"from server.config import get_settings; s=get_settings(); print('configured:', s.gemini_configured, '| mode:', s.mode)\"")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
