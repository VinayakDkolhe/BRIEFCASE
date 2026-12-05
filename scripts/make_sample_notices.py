#!/usr/bin/env python3
"""Build the two downloadable sample notices shown in the app.

Run from the project root:

    ./venv/bin/python scripts/make_sample_notices.py

The PDFs are plain, standard-library output so this script does not add a PDF
library to the runtime requirements. They are intentionally realistic enough
to exercise the parser: both contain a dated demand, an amount, and a clear
response window.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "static" / "samples"

PAGE_WIDTH = 595.28  # A4, points
PAGE_HEIGHT = 841.89
MARGIN_LEFT = 64
MARGIN_RIGHT = 64
MARGIN_TOP = 64
MARGIN_BOTTOM = 64
BODY_SIZE = 10.5
BODY_LEADING = 15
TITLE_SIZE = 15

CHEQUE_NOTICE = """SETHI & ASSOCIATES
Advocates & Legal Consultants
204, Court Chambers, MG Road, Pune 411001

LEGAL NOTICE UNDER SECTION 138 OF THE NEGOTIABLE INSTRUMENTS ACT, 1881

Date: 23 November 2026

To,
Mr. Rahul Sharma,
Flat 4B, Green Park Society,
Pune 411045

Under instructions from our client, ABC Finance Ltd., we serve you the following notice.

1. You issued cheque No. 123456 dated 8 November 2026 for Rs. 1,85,000 drawn on State Bank of India, FC Road Branch, Pune, in favour of our client towards repayment of a business loan.

2. The cheque was presented for payment on 15 November 2026 and was returned unpaid on 17 November 2026 with the bank remark "insufficient funds". A copy of the cheque return memo is enclosed.

3. Despite repeated requests, you have failed and neglected to pay Rs. 1,85,000.

4. You are hereby called upon to pay Rs. 1,85,000 within 15 days of receipt of this notice. If you fail to do so, our client will initiate criminal proceedings against you under Section 138 of the Negotiable Instruments Act, 1881, at your risk as to costs and consequences.

Yours faithfully,
P. R. Deshmukh
Advocate for ABC Finance Ltd."""

RENT_NOTICE = """NOTICE TO QUIT AND DEMAND FOR ARREARS OF RENT

Date: 18 November 2026

From:
Mr. Suresh Patil,
Owner, Shop No. 7, Laxmi Complex,
Station Road, Nashik 422001

To:
Ms. Farida Khan,
Proprietor, New Look Tailors,
Shop No. 7, Laxmi Complex,
Station Road, Nashik 422001

Sir / Madam,

You are a tenant of the above shop under a lease agreement dated 2 January 2025. The monthly rent is twenty-four thousand rupees, payable on or before the 5th day of every English calendar month.

You have failed to pay rent for the months of August, September and October. A sum of Rs. 81,000 is due as arrears of rent and maintenance charges.

Despite oral requests and WhatsApp messages, you have not cleared the arrears. You have also sub-let a portion of the premises without my written consent, which is contrary to the lease agreement and the applicable rent control law.

I therefore call upon you to pay the arrears of Rs. 81,000 within 30 days and to vacate the premises on or before 18 December 2026. If you fail to comply, I shall be compelled to file an eviction suit and a recovery case before the competent civil court and to claim mesne profits and costs.

Please treat this as a formal notice under the applicable rent control law and the Transfer of Property Act, 1882.

Yours faithfully,
Suresh Patil
Owner"""


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap(text: str, width: int = 88) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        if len(current) + 1 + len(word) <= width:
            current += " " + word
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def _build_pages(text: str) -> list[str]:
    pages: list[str] = []
    commands: list[str] = []
    y = PAGE_HEIGHT - MARGIN_TOP

    def new_page() -> None:
        nonlocal commands, y
        if commands:
            pages.append("\n".join(commands))
        commands = []
        y = PAGE_HEIGHT - MARGIN_TOP

    def ensure_space(height: float) -> None:
        nonlocal y
        if y - height < MARGIN_BOTTOM:
            new_page()

    def write_line(line: str, *, size: float = BODY_SIZE, bold: bool = False) -> None:
        nonlocal y
        ensure_space(BODY_LEADING)
        font = "F2" if bold else "F1"
        commands.append(
            f"BT /{font} {size:.1f} Tf {MARGIN_LEFT} {y:.1f} Td ({_escape(line)}) Tj ET"
        )
        y -= BODY_LEADING

    blocks = text.split("\n")
    for index, raw in enumerate(blocks):
        line = raw.strip()
        if not line:
            y -= BODY_LEADING * 0.55
            continue
        is_header = index < 3 and "NOTICE" not in line
        if line.startswith("LEGAL NOTICE") or line.startswith("NOTICE TO QUIT"):
            ensure_space(BODY_LEADING * 2)
            write_line(line, size=TITLE_SIZE, bold=True)
            y -= BODY_LEADING * 0.35
        elif is_header:
            write_line(line, size=11 if index == 0 else 9.5, bold=index == 0)
        elif line in {"From:", "To,", "To:"}:
            y -= BODY_LEADING * 0.2
            write_line(line, bold=True)
        else:
            for wrapped in _wrap(line):
                write_line(wrapped)

    if commands:
        pages.append("\n".join(commands))
    return pages


def _pdf_bytes(pages: list[str]) -> bytes:
    objects: list[bytes] = []

    def add(body: str) -> None:
        objects.append(body.encode("latin-1"))

    add("<< /Type /Catalog /Pages 2 0 R >>")
    page_ids = [5 + 2 * i for i in range(len(pages))]
    kids = " ".join(f"{page_id} 0 R" for page_id in page_ids)
    add(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>")
    add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")

    for index, content in enumerate(pages):
        content_id = 6 + 2 * index
        add(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_WIDTH:.2f} {PAGE_HEIGHT:.2f}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {content_id} 0 R >>"
        )
        stream = content.encode("latin-1")
        add(f"<< /Length {len(stream)} >>\nstream\n{content}\nendstream")

    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for number, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output.extend(f"{number} 0 obj\n".encode("ascii"))
        output.extend(body)
        output.extend(b"\nendobj\n")

    xref_offset = len(output)
    output.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    output.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    output.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(output)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    notices = {
        "cheque-bounce-notice.pdf": CHEQUE_NOTICE,
        "rent-eviction-notice.pdf": RENT_NOTICE,
    }
    for filename, text in notices.items():
        path = OUTPUT_DIR / filename
        path.write_bytes(_pdf_bytes(_build_pages(text)))
        print(f"wrote {path.relative_to(ROOT)} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
