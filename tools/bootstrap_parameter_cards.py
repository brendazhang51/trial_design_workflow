"""One-time generator for skill/ts-domain/reference/parameters.yaml.

Cards are built from the regulatory profile (tier), the pinned CT (TSPARM), the
CDISC TS codetable (response codelist) and policies v2 (source detail). The
reading hints below (section, source, defaults, dictionary) come from the skill
plan sections 6-8. After generation the cards are hand-edited, so this script
refuses to overwrite an existing file.
"""

import argparse
import json
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skill/ts-domain/scripts"))
from ts_reference import (  # noqa: E402
    NY_CODELIST,
    ParameterCard,
    load_regulatory,
    read_codetable,
    read_nci_terminology,
    tsparm_labels,
)

TIER3_COMMON = ["DOSE", "DOSU", "DOSFRQ", "ROUTE", "RANDOM", "TINDTP"]
SECTION = {
    "TITLE": ["title_page", "synopsis"],
    "SPONSOR": ["title_page"],
    "REGID": ["title_page", "synopsis"],
    "INDIC": ["title_page", "synopsis"],
    "THERAREA": ["title_page", "synopsis"],
    "RDIND": ["synopsis", "design"],
    "OBJPRIM": ["synopsis", "objectives"],
    "OBJSEC": ["synopsis", "objectives"],
    "OUTMSPRI": ["synopsis", "endpoints"],
    "OUTMSSEC": ["synopsis", "endpoints"],
    "OUTMSEXP": ["synopsis", "endpoints"],
    "CRMDUR": ["endpoints"],
    "SDMDUR": ["endpoints"],
    "RLPSCRIT": ["endpoints"],
    "AGEMIN": ["synopsis", "eligibility"],
    "AGEMAX": ["synopsis", "eligibility"],
    "SEXPOP": ["eligibility"],
    "HLTSUBJI": ["eligibility"],
    "PDSTIND": ["eligibility"],
    "TDIGRP": ["eligibility"],
    "PLANSUB": ["synopsis", "statistics"],
    "RANDQT": ["design", "statistics"],
    "STRATFCT": ["design", "statistics"],
    "STOPRULE": ["design", "statistics"],
    "TRT": ["synopsis", "treatment"],
    "COMPTRT": ["synopsis", "treatment"],
    "CURTRT": ["eligibility", "treatment"],
    "PCLAS": ["treatment"],
    "DOSE": ["treatment"],
    "DOSU": ["treatment"],
    "DOSFRQ": ["treatment"],
    "ROUTE": ["treatment"],
    "LENGTH": ["design", "schedule"],
    **{
        code: ["schedule", "design"]
        for code in (
            "EGBLIND",
            "EGCTMON",
            "EGLEADPR",
            "EGLEADSM",
            "EGRDMETH",
            "EGREPLBL",
            "EGREPLTR",
            "EGTWVALG",
        )
    },  # fmt: skip
}
CONFIG = {
    "ACTSUB", "SSTDTC", "SENDTC", "DCUTDTC", "DCUTDESC", "ONGOSIND", "PIPIND",
    "PDPSTIND", "SDTMVER", "SDTIGVER", "FCNTRY", "CTAUG", "FDATCHSP", "SPREFID",
}  # fmt: skip
DERIVED = {
    "PDSTIND": "Derived: N when AGEMIN >= P18Y; otherwise read eligibility.",
    "NARMS": "Derived: count of planned arms in the design section.",
    "LENGTH": "Derived: sum of planned periods per subject (screening + treatment + "
    "follow-up) as an ISO 8601 duration.",
    "RANDQT": "Derived: share of subjects randomized to investigational treatment from the "
    "allocation ratio (1 = all subjects).",
}
DEFAULT = {"ADAPT": "N", "ADDON": "N", "EXTTIND": "N", "RDIND": "N", "SEXPOP": "BOTH"}
# User decision 2026-12-16: the study uses SDTM 2.0 and SDTMIG 3.4.
VERSION = {
    "SDTMVER": ("2.0", "SDTM model version used for the study."),
    "SDTIGVER": ("3.4", "SDTMIG version used for the study."),
}
DICTIONARY = {
    "TRT": "UNII",
    "COMPTRT": "UNII",
    "CURTRT": "UNII",
    "INDIC": "SNOMED",
    "TDIGRP": "SNOMED",
    "PCLAS": "MED-RT",
    "SPONSOR": "D-U-N-S NUMBER",
    "FCNTRY": "ISO 3166-1 alpha-3",
    "REGID": "registry",
    # No response codelist in the 2026-09-25 TS codetable; v3 left these unselected.
    "EGLEADPR": "unselected",
    "EGRDMETH": "unselected",
}
VALUE_TYPE = {"integer", "decimal", "duration", "date", "text"}


def card(code, tier, page, profile_row, policy, label, codelists):
    if len(codelists) > 1:
        raise ValueError(f"{code}: several response codelists {sorted(codelists)}")
    codelist = next(iter(codelists), None)
    if code in DICTIONARY:
        value_type = "external"
    elif codelist:
        value_type = "yn" if codelist == NY_CODELIST else "codelist"
    elif policy["response"] in VALUE_TYPE:
        value_type = policy["response"]
    else:
        raise ValueError(f"{code}: no codelist or value type ({policy['response']})")
    guidance = [VERSION[code][1] if code in VERSION else policy["source_detail"]]
    if profile_row and profile_row["fda_notes"]:
        guidance.append(f"FDA note: {profile_row['fda_notes']}")
    if code in DERIVED:
        guidance.append(DERIVED[code])
    if code in DEFAULT:
        guidance.append(f"Default {DEFAULT[code]} when the protocol is silent.")
    if code in VERSION:
        guidance.append(f"Default {VERSION[code][0]} (user decision 2026-12-16).")
    source = "config" if code in CONFIG else "derived" if code in DERIVED else "protocol"
    return ParameterCard(
        tsparmcd=code,
        tsparm=label,
        tier=tier,
        tier_source=f"fda-sdtcg-v6.3-clinical p.{page}" if page else None,
        source=source,
        section=["config"] if source == "config" else SECTION.get(code, ["synopsis", "design"]),
        value_type=value_type,
        codelist=codelist if value_type in {"codelist", "yn"} else None,
        dictionary=DICTIONARY.get(code),
        guidance=" ".join(guidance),
        default=DEFAULT.get(code) or VERSION.get(code, (None,))[0],
        multiple=bool((profile_row and profile_row["multiple_rows"]) or policy["repeat"]),
    ).model_dump(mode="json")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--policies", type=Path, required=True)
    parser.add_argument("--ct", type=Path, required=True)
    parser.add_argument("--codetable", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit(f"{args.output} exists; cards are hand-edited after bootstrap")
    profile = load_regulatory(args.profile)
    policies = {
        p["code"]: p for p in json.loads(args.policies.read_text(encoding="utf-8"))["parameters"]
    }
    labels = tsparm_labels(read_nci_terminology(args.ct, {"C66738", "C67152"}))
    codetable = read_codetable(args.codetable)
    rows = {p.tsparmcd: p.model_dump() for p in profile.parameters}
    codes = [p.tsparmcd for p in profile.parameters] + TIER3_COMMON
    cards = [
        card(
            code,
            profile.tier(code),
            rows.get(code, {}).get("page"),
            rows.get(code),
            policies[code],
            labels[code],
            codetable.get(code, set()),
        )
        for code in codes
    ]
    cards.sort(key=lambda c: (c["tier"], c["tsparmcd"]))
    args.output.write_text(
        yaml.safe_dump(cards, sort_keys=False, allow_unicode=True, width=88), encoding="utf-8"
    )
    print(f"{len(cards)} cards -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
