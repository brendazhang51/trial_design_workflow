"""Build the FDA sdTCG clinical TS regulatory profile from a local PDF.

Reads Appendix B ("Trial Summary (TS) Parameters for Submission - Clinical"),
records every row with its printed page and PDF page index, and takes TSPARM
labels from the pinned NCI EVS CT workbook. Any row whose TSPARM text does not
match CT stops the build instead of being repaired.

    uv run --locked python tools/build_regulatory_profile.py \
      --pdf data/standards/local/sdTCG-v6.3-October-2026-FINAL.pdf \
      --ct data/standards/local/terminology/SDTM_CT_2026-09-25.xlsx \
      --output skill/ts-domain/reference/fda-sdtcg-v6.3-clinical.json
"""

import argparse
import json
import re
import sys
from pathlib import Path

from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skill/ts-domain/scripts"))
from ts_reference import (  # noqa: E402
    RegulatoryProfile,
    read_nci_terminology,
    sha256_file,
    tsparm_labels,
)

START = "Appendix B: Trial Summary (TS) Parameters for Submission"
STOP = "Appendix C: Trial Summary (TS) Parameters for Submission"
TABLE_HEADER = "TSPARMCD TSPARM FDA Notes"
ROW = re.compile(r"^(Y|Conditional) ([A-Z][A-Z0-9]{1,7})\b(.*)$")
PRINTED = re.compile(r"Page (\d+) of \d+")
URL = (
    "https://www.hhs.gov/guidance/sites/default/files/hhs-guidance-documents/"
    "FDA/sdTCG-v6.3-October-2026-FINAL.pdf"
)


def appendix_rows(reader: PdfReader):
    started = False
    for index, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        if STOP in text:
            return
        if START in text:
            started = True
        if not started:
            continue
        printed = int(PRINTED.search(text)[1])
        lines = text.splitlines()
        body = lines[next(i for i, line in enumerate(lines) if TABLE_HEADER in line) + 1 :]
        row = None
        for line in body:
            if match := ROW.match(line.strip()):
                if row:
                    yield row
                row = {"flag": match[1], "tsparmcd": match[2], "text": [match[3]]}
                row.update(page=printed, pdf_page_index=index)
            elif row:
                row["text"].append(line)
        if row:
            yield row
    raise ValueError("Appendix C heading not found after Appendix B")


def build(pdf: Path, ct: Path) -> dict:
    labels = tsparm_labels(read_nci_terminology(ct, {"C66738", "C67152"}))
    releases = {t["release"] for t in read_nci_terminology(ct, {"C66738"})["C66738"]}
    if len(releases) != 1:
        raise ValueError(f"expected one CT release, found {sorted(releases)}")
    parameters = []
    for row in appendix_rows(PdfReader(pdf)):
        code = row["tsparmcd"]
        if code not in labels:
            raise ValueError(f"{code} is not in TSPARMCD C66738 of the supplied CT")
        text = " ".join(" ".join(row["text"]).split())
        if not text.startswith(labels[code]):
            raise ValueError(f"{code}: TSPARM text {text!r} does not start with CT label")
        notes = text[len(labels[code]) :].strip() or None
        parameters.append(
            {
                "tsparmcd": code,
                "tsparm": labels[code],
                "flag": row["flag"],
                "fda_notes": notes,
                "multiple_rows": bool(notes and "as many rows as needed" in notes),
                "page": row["page"],
                "pdf_page_index": row["pdf_page_index"],
            }
        )
    profile = {
        "schema_version": "1",
        "profile_id": "fda-sdtcg-v6.3-clinical",
        "source": {
            "title": "FDA Study Data Technical Conformance Guide",
            "version": "6.3",
            "date": "2026-10",
            "locator": "Appendix B: Trial Summary (TS) Parameters for Submission - Clinical",
            "filename": pdf.name,
            "url": URL,
            "sha256": sha256_file(pdf),
        },
        "ct_release": releases.pop().removeprefix("SDTM CT "),
        "ct_sha256": sha256_file(ct),
        "parameters": parameters,
    }
    return RegulatoryProfile.model_validate(profile).model_dump(mode="json")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--ct", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    profile = build(args.pdf, args.ct)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(profile, indent=2, ensure_ascii=False) + "\n")
    flags = [p["flag"] for p in profile["parameters"]]
    print(f"Y={flags.count('Y')} Conditional={flags.count('Conditional')} -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
