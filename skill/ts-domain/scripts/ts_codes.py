"""Attach TSVALCD, TSVCDREF and TSVCDVER to a chosen TSVAL from pinned files.

The model picks a submission value; this module finds its code. Lookup order is
exact submission value, exact synonym, then case/whitespace-normalised match.
There is no fuzzy matching. Routing follows reference/dictionaries.md.
"""

import csv
import json
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

from ts_ct import CTSubset
from ts_reference import REFERENCE, ParameterCard

PLACEBO = "PLACEBO"
ISO_8601 = "ISO 8601"  # DICTNAM is extensible; SDTMIG v3.4 p.418 names ISO 8601.
EXTERNAL_REF = {
    "UNII": ("UNII", r"^[A-Z0-9]{10}$"),
    "SNOMED": ("SNOMED", r"^\d{6,18}$"),
    "MED-RT": ("MED-RT", r"^N\d{10}$"),
    "D-U-N-S NUMBER": ("D-U-N-S NUMBER", r"^\d{9}$"),
}


class CodeLookupError(ValueError):
    """A value cannot be coded from the pinned files; a validator failure."""


class CodelistNotInRelease(CodeLookupError):
    """The study's CT release does not have this codelist; the row is flagged, not failed."""


@dataclass(frozen=True)
class Term:
    codelist: str
    code: str
    value: str
    synonyms: tuple[str, ...]


@dataclass(frozen=True)
class Coded:
    tsval: str
    tsvalcd: str | None
    tsvcdref: str | None
    tsvcdver: str | None
    match: str
    flags: tuple[str, ...] = field(default=())


def normalise(text: str) -> str:
    return " ".join(text.split()).casefold()


class Dictionaries:
    def __init__(
        self,
        reference: Path = REFERENCE,
        ct: CTSubset | None = None,
    ):
        """The bundled CT, or the release read from the user's CT file."""
        sources = json.loads((reference / "sources.json").read_text(encoding="utf-8"))
        with (reference / sources["ct"]["file"]).open(encoding="utf-8", newline="") as f:
            bundled = list(csv.DictReader(f))
        self.subset = ct
        self.release = ct.release if ct else sources["ct"]["release"]
        self.missing = set(ct.missing) if ct else set()
        self.origin = (
            f"{ct.manifest['source_filename']}, {ct.manifest['release_source']}"
            if ct
            else "bundled with the skill; no CT file was given"
        )
        self.terms: dict[str, list[Term]] = {}
        for row in ct.rows if ct else bundled:
            synonyms = tuple(s.strip() for s in row["synonyms"].split(";") if s.strip())
            term = Term(row["codelist"], row["code"], row["submission_value"], synonyms)
            self.terms.setdefault(row["codelist"], []).append(term)
        with (reference / sources["countries"]["file"]).open(encoding="utf-8") as f:
            self.countries = {
                r["alpha3"]: tuple(
                    n for n in (r["name"], r["common_name"], r["official_name"]) if n
                )
                for r in csv.DictReader(f)
            }
        self.dictnam = {t.value for t in self.terms["C66788"]}
        # DICTNAM is extensible: a name only the bundled release has is kept and flagged.
        self.known_names = self.dictnam | {
            r["submission_value"] for r in bundled if r["codelist"] == "C66788"
        }
        names = {t.code: t.value for t in self.terms["C67152"]}
        self.labels = {t.value: names[t.code] for t in self.terms["C66738"] if t.code in names}

    def lookup(self, codelist: str, value: str) -> tuple[Term, str]:
        if codelist in self.missing:
            raise CodelistNotInRelease(f"codelist {codelist} is not in CT {self.release}")
        if codelist not in self.terms:
            raise CodeLookupError(f"codelist {codelist} is not in the pinned CT subset")
        terms = self.terms[codelist]
        for kind, matches in (
            ("exact", [t for t in terms if t.value == value]),
            ("synonym", [t for t in terms if value in t.synonyms]),
            (
                "normalised",
                [
                    t
                    for t in terms
                    if normalise(value) in {normalise(t.value), *map(normalise, t.synonyms)}
                ],
            ),
        ):
            codes = {t.code for t in matches}
            if len(codes) == 1:
                return matches[0], kind
            if len(codes) > 1:
                raise CodeLookupError(f"{value!r} is ambiguous in {codelist}: {sorted(codes)}")
        raise CodeLookupError(f"{value!r} is not a term in codelist {codelist}")

    def country(self, value: str) -> tuple[str, str]:
        if value in self.countries:
            return value, "exact"
        codes = {
            a for a, names in self.countries.items() if normalise(value) in map(normalise, names)
        }
        if len(codes) == 1:
            return codes.pop(), "normalised"
        if codes:
            raise CodeLookupError(f"{value!r} is ambiguous among countries {sorted(codes)}")
        raise CodeLookupError(f"{value!r} is not in the pinned ISO 3166 alpha-3 list")

    def dictionary_name(self, name: str) -> str:
        if name not in self.known_names:
            raise CodeLookupError(f"{name!r} is not a DICTNAM (C66788) term")
        return name

    def code(self, card: ParameterCard, value: str, **options) -> Coded:
        """Code one TSVAL for a card; flag a TSVCDREF the study's CT release does not list."""
        coded = self.route(card, value, **options)
        name = coded.tsvcdref
        if name in (None, ISO_8601) or name in self.dictnam:
            return coded
        reason = f"TSVCDREF {name} is not in DICTNAM of CT {self.release}; confirm"
        return replace(coded, flags=(*coded.flags, reason))

    def route(
        self,
        card: ParameterCard,
        value: str,
        *,
        external_code: str | None = None,
        reference: str | None = None,
        version: str | None = None,
    ) -> Coded:
        """External codes must come from the user: config or an uploaded code list."""
        kind = card.value_type
        if kind in {"codelist", "yn"}:
            term, match = self.lookup(card.codelist, value)
            return Coded(
                term.value, term.code, self.dictionary_name("CDISC CT"), self.release, match
            )
        if kind in {"duration", "date"}:
            return Coded(value, None, ISO_8601, None, "literal")
        if kind in {"integer", "decimal", "text"}:
            return Coded(value, None, None, None, "literal")
        if card.dictionary == "ISO 3166-1 alpha-3":
            alpha3, match = self.country(value)
            return Coded(alpha3, None, self.dictionary_name("ISO 3166"), None, match)
        if card.dictionary == "registry":
            if reference is None and value.startswith("NCT"):
                reference = "ClinicalTrials.gov"
            if reference is None:
                raise CodeLookupError(f"registry for {value!r} must be named")
            return Coded(value, value, self.dictionary_name(reference), None, "literal")
        if card.tsparmcd == "COMPTRT" and value == PLACEBO:
            return Coded(value, None, None, None, "literal")  # User decision D1, 2026-12-16
        if card.dictionary in EXTERNAL_REF:
            name, pattern = EXTERNAL_REF[card.dictionary]
            if external_code is None:
                return Coded(value, None, None, None, "literal", ("EXTERNAL_CODE_NOT_VERIFIED",))
            if not re.fullmatch(pattern, external_code):
                raise CodeLookupError(f"{external_code!r} is not a valid {name} code")
            return Coded(value, external_code, self.dictionary_name(name), version, "external")
        if card.dictionary == "unselected":
            return Coded(value, None, None, None, "literal", ("NO_RESPONSE_TERMINOLOGY",))
        raise CodeLookupError(f"{card.tsparmcd}: no routing for {card.dictionary!r}")
