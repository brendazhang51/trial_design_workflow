"""Typed reference data for the one-click TS skill and its offline checks.

The regulatory profile lists FDA sdTCG Appendix B rows (Tier 1 = "Y", Tier 2 =
"Conditional"). Parameter cards tell the skill how to read and code each
TSPARMCD. Neither file may carry a code that is not traceable to a pinned file.
"""

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

REFERENCE = Path(__file__).resolve().parents[1] / "reference"
CODE = r"^C\d+$"
TSPARMCD = r"^[A-Z][A-Z0-9]{0,7}$"
SECTIONS = (
    "title_page",
    "synopsis",
    "objectives",
    "endpoints",
    "design",
    "eligibility",
    "treatment",
    "statistics",
    "schedule",
    "config",
)
NY_CODELIST = "C66742"


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Finding(Model):
    severity: Literal["error", "warning"]
    code: str
    subject: str
    message: str


class RegulatorySource(Model):
    title: str
    version: str
    date: str
    locator: str
    filename: str
    url: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class RegulatoryParameter(Model):
    tsparmcd: str = Field(pattern=TSPARMCD)
    tsparm: str = Field(min_length=1)
    flag: Literal["Y", "Conditional"]
    fda_notes: str | None
    multiple_rows: bool
    page: int = Field(ge=1, description="Printed page number")
    pdf_page_index: int = Field(ge=0, description="Zero-based PDF page index")


class RegulatoryProfile(Model):
    schema_version: Literal["1"]
    profile_id: str
    source: RegulatorySource
    ct_release: str
    ct_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    parameters: list[RegulatoryParameter] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_codes(self):
        codes = [p.tsparmcd for p in self.parameters]
        duplicates = sorted({c for c in codes if codes.count(c) > 1})
        if duplicates:
            raise ValueError(f"duplicate TSPARMCD: {', '.join(duplicates)}")
        return self

    def tier(self, tsparmcd: str) -> int:
        flags = {p.tsparmcd: p.flag for p in self.parameters}
        return {"Y": 1, "Conditional": 2}.get(flags.get(tsparmcd), 3)


class ParameterCard(Model):
    tsparmcd: str = Field(pattern=TSPARMCD)
    tsparm: str = Field(min_length=1)
    tier: Literal[1, 2, 3]
    tier_source: str | None
    source: Literal["protocol", "config", "derived"]
    section: list[Literal[SECTIONS]] = Field(min_length=1)
    value_type: Literal[
        "codelist", "yn", "integer", "decimal", "duration", "date", "text", "external"
    ]
    codelist: str | None = Field(default=None, pattern=CODE)
    dictionary: str | None = None
    guidance: str = Field(min_length=1)
    default: str | None = None
    multiple: bool

    @model_validator(mode="after")
    def coherent(self):
        coded = self.value_type in {"codelist", "yn"}
        if coded != (self.codelist is not None):
            raise ValueError(f"{self.tsparmcd}: codelist is required only for codelist/yn")
        if self.value_type == "yn" and self.codelist != NY_CODELIST:
            raise ValueError(f"{self.tsparmcd}: yn cards use the NY codelist {NY_CODELIST}")
        if (self.value_type == "external") != (self.dictionary is not None):
            raise ValueError(f"{self.tsparmcd}: dictionary is required only for external")
        if (self.tier in {1, 2}) != (self.tier_source is not None):
            raise ValueError(f"{self.tsparmcd}: tier_source is required only for Tier 1/2")
        return self


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_regulatory(path: Path) -> RegulatoryProfile:
    return RegulatoryProfile.model_validate(json.loads(path.read_text(encoding="utf-8")))


def load_cards(path: Path) -> list[ParameterCard]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("parameters.yaml must be a list of cards")
    cards = [ParameterCard.model_validate(card) for card in raw]
    codes = [c.tsparmcd for c in cards]
    duplicates = sorted({c for c in codes if codes.count(c) > 1})
    if duplicates:
        raise ValueError(f"duplicate cards: {', '.join(duplicates)}")
    return cards


def read_nci_terminology(path: Path, codelists: set[str]) -> dict[str, list[dict]]:
    """Read selected codelists from an NCI EVS SDTM Terminology workbook."""
    from openpyxl import load_workbook

    sheet = load_workbook(path, read_only=True)["Terminology"]
    rows = sheet.iter_rows(values_only=True)
    header = next(rows)
    expected = ("Code", "Codelist Code", "Codelist Extensible (Yes/No)", "Codelist Name")
    if tuple(header[:4]) != expected:
        raise ValueError("unexpected NCI EVS Terminology header")
    terms: dict[str, list[dict]] = defaultdict(list)
    for code, codelist, _, name, value, synonyms, _, preferred, release in rows:
        if codelist in codelists:
            terms[codelist].append(
                {
                    "code": code,
                    "value": value,
                    "synonyms": synonyms,
                    "preferred_term": preferred,
                    "codelist_name": name,
                    "release": release,
                }
            )
    return dict(terms)


def tsparm_labels(terms: dict[str, list[dict]]) -> dict[str, str]:
    """Pair TSPARMCD (C66738) and TSPARM (C67152) terms by their shared concept code."""
    names = {t["code"]: t["value"] for t in terms.get("C67152", [])}
    return {t["value"]: names[t["code"]] for t in terms.get("C66738", []) if t["code"] in names}


def read_codetable(path: Path) -> dict[str, set[str]]:
    """TSPARMCD -> response codelist codes from the CDISC TS codetable mapping."""
    from openpyxl import load_workbook

    rows = load_workbook(path, read_only=True).worksheets[0].iter_rows(values_only=True)
    header = next(rows)
    groups = [
        (j, m[1])
        for j, h in enumerate(header)
        if j > 3 and (m := re.search(r"codelist code = (C\d+)", h or ""))
    ]
    extra = next(j for j, h in enumerate(header) if (h or "").startswith("Additional Response"))
    mapping: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        if not row[1]:
            continue
        mapping[row[1]].update(codelist for j, codelist in groups if row[j])
        if row[extra]:
            mapping[row[1]].update(re.findall(r"\((C\d+)\)", row[extra]))
    return dict(mapping)


def check_regulatory(
    profile: RegulatoryProfile,
    labels: dict[str, str] | None,
    pdf: Path | None,
) -> list[Finding]:
    findings = []
    if pdf is None or not pdf.exists():
        findings.append(
            Finding(
                severity="warning",
                code="SOURCE_NOT_LOCAL",
                subject=profile.source.filename,
                message="Regulatory source PDF is not available locally; hash not checked.",
            )
        )
    elif sha256_file(pdf) != profile.source.sha256:
        findings.append(
            Finding(
                severity="error",
                code="SOURCE_HASH_MISMATCH",
                subject=profile.source.filename,
                message="Local PDF does not match the pinned SHA-256.",
            )
        )
    if labels is None:
        findings.append(
            Finding(
                severity="warning",
                code="CT_NOT_CHECKED",
                subject=profile.ct_release,
                message="CT TSPARMCD universe not supplied; codes not checked against CT.",
            )
        )
        return findings
    for parameter in profile.parameters:
        if parameter.tsparmcd not in labels:
            findings.append(
                Finding(
                    severity="error",
                    code="TSPARMCD_NOT_IN_CT",
                    subject=parameter.tsparmcd,
                    message=f"Not in TSPARMCD codelist C66738 for CT {profile.ct_release}.",
                )
            )
        elif labels[parameter.tsparmcd] != parameter.tsparm:
            findings.append(
                Finding(
                    severity="error",
                    code="TSPARM_MISMATCH",
                    subject=parameter.tsparmcd,
                    message=f"CT TSPARM is {labels[parameter.tsparmcd]!r}.",
                )
            )
    return findings


def check_cards(
    cards: list[ParameterCard],
    profile: RegulatoryProfile,
    labels: dict[str, str] | None,
    codetable: dict[str, set[str]] | None,
) -> list[Finding]:
    findings = []
    by_code = {c.tsparmcd: c for c in cards}
    pages = {p.tsparmcd: p.page for p in profile.parameters}
    for parameter in profile.parameters:
        if parameter.tsparmcd not in by_code:
            findings.append(
                Finding(
                    severity="error",
                    code="CARD_MISSING",
                    subject=parameter.tsparmcd,
                    message=f"Tier {profile.tier(parameter.tsparmcd)} parameter has no card.",
                )
            )
    for card in cards:
        tier = profile.tier(card.tsparmcd)
        if card.tier != tier:
            findings.append(
                Finding(
                    severity="error",
                    code="TIER_MISMATCH",
                    subject=card.tsparmcd,
                    message=f"Card says Tier {card.tier}; {profile.profile_id} gives Tier {tier}.",
                )
            )
        elif tier in {1, 2}:
            expected = f"{profile.profile_id} p.{pages[card.tsparmcd]}"
            if card.tier_source != expected:
                findings.append(
                    Finding(
                        severity="error",
                        code="TIER_SOURCE_MISMATCH",
                        subject=card.tsparmcd,
                        message=f"tier_source must be {expected!r}.",
                    )
                )
        if labels is not None and labels.get(card.tsparmcd) != card.tsparm:
            findings.append(
                Finding(
                    severity="error",
                    code="TSPARM_MISMATCH",
                    subject=card.tsparmcd,
                    message=f"CT TSPARM is {labels.get(card.tsparmcd)!r}.",
                )
            )
        if codetable is not None:
            expected_lists = codetable.get(card.tsparmcd, set())
            actual = {card.codelist} if card.codelist else set()
            if actual != expected_lists:
                findings.append(
                    Finding(
                        severity="error",
                        code="CODELIST_MISMATCH",
                        subject=card.tsparmcd,
                        message=f"Codetable response codelists are {sorted(expected_lists)}.",
                    )
                )
    if labels is None or codetable is None:
        findings.append(
            Finding(
                severity="warning",
                code="CARDS_NOT_CHECKED_AGAINST_SOURCES",
                subject="parameters.yaml",
                message="CT or TS codetable not supplied; labels/codelists not cross-checked.",
            )
        )
    return findings
