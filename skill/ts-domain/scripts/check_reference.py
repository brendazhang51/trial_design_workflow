"""Validate the skill's regulatory profile and parameter cards offline.

    uv run --locked python skill/ts-domain/scripts/check_reference.py \
      --pdf data/standards/local/sdTCG-v6.3-October-2026-FINAL.pdf \
      --ct data/standards/local/terminology/SDTM_CT_2026-09-25.xlsx \
      --codetable data/standards/local/ts-codetable/TS_Codetable_Mapping_2026-09-25.xlsx

Local sources are optional; a missing one is reported as a warning. Exit 1 when
any error finding remains.
"""

import argparse
import json
from collections import Counter
from pathlib import Path

from ts_reference import (
    REFERENCE,
    check_cards,
    check_regulatory,
    load_cards,
    load_regulatory,
    read_codetable,
    read_nci_terminology,
    tsparm_labels,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", type=Path, default=REFERENCE / "fda-sdtcg-v6.3-clinical.json")
    parser.add_argument("--cards", type=Path, default=REFERENCE / "parameters.yaml")
    parser.add_argument("--pdf", type=Path, help="Local regulatory source PDF")
    parser.add_argument("--ct", type=Path, help="Local NCI EVS SDTM Terminology workbook")
    parser.add_argument("--codetable", type=Path, help="Local CDISC TS codetable mapping")
    args = parser.parse_args(argv)
    profile = load_regulatory(args.profile)
    cards = load_cards(args.cards)
    labels = tsparm_labels(read_nci_terminology(args.ct, {"C66738", "C67152"})) if args.ct else None
    codetable = read_codetable(args.codetable) if args.codetable else None
    findings = check_regulatory(profile, labels, args.pdf) + check_cards(
        cards, profile, labels, codetable
    )
    summary = {
        "profile": profile.profile_id,
        "flags": dict(Counter(p.flag for p in profile.parameters)),
        "cards_by_tier": {str(k): v for k, v in sorted(Counter(c.tier for c in cards).items())},
        "findings": [f.model_dump() for f in findings],
    }
    print(json.dumps(summary, indent=2))
    return 1 if any(f.severity == "error" for f in findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
