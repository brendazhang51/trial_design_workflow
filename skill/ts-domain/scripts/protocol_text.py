# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "pypdf>=6,<7",
# ]
# ///
"""Write a local protocol PDF as page-marked text for reading, quoting and citing.

    uv run --locked --script <skill>/scripts/protocol_text.py \
      --pdf protocol.pdf --output work/protocol.txt

Each page starts with "=== PDF page <n> (printed <label>) ===", where n is 1-based
and the printed label is the page's own footer/header number when one is found.
Nothing leaves the machine.
"""

import argparse
import re
from pathlib import Path

from pypdf import PdfReader


def printed_label(text: str) -> str | None:
    """The page's own number from its first or last lines: 'Page: 6 of 88', '6 of 88', '12'."""
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    for line in lines[:8] + lines[-8:]:
        match = re.fullmatch(r"(?:Page:?\s*)?(\d{1,4})(?:\s+of\s+\d+)?", line, re.I)
        if match:
            return match[1]
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    reader = PdfReader(args.pdf)
    chunks = []
    for number, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        label = printed_label(text) or "n/a"
        chunks.append(f"=== PDF page {number} (printed {label}) ===\n{text.strip()}\n")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(chunks), encoding="utf-8")
    print(f"{len(reader.pages)} pages -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
