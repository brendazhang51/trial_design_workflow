"""Turn params.json + study_config.yaml into TS rows, with QC (skill plan §8–§10).

Errors stop the build: nothing is written. Real gaps become FLAG rows that are
written and listed first in the Notes sheet.
"""

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from registry import disagreement
from ts_codes import PLACEBO, CodelistNotInRelease, CodeLookupError, Dictionaries, normalise
from ts_ct import WHICH_FILE, CTFileError, CTSubset, load_ct
from ts_inputs import CONFIG_PARAMETERS, Params, ParamValue, StudyConfig
from ts_lists import LIST_FILES, CodeList, read_list
from ts_reference import REFERENCE, ParameterCard, load_cards, load_regulatory

DURATION = re.compile(
    r"^P(?=\d|T\d)(\d+(\.\d+)?Y)?(\d+(\.\d+)?M)?(\d+(\.\d+)?W)?(\d+(\.\d+)?D)?"
    r"(T(?=\d)(\d+(\.\d+)?H)?(\d+(\.\d+)?M)?(\d+(\.\d+)?S)?)?$"
)
DATE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")
NUMBER = {"integer": re.compile(r"^\d+$"), "decimal": re.compile(r"^\d+(\.\d+)?$")}
# Null flavours backed by SDTMIG v3.4 TS Assumption 10 (p.418) and Assumption 17 (p.419).
NULL_FLAVORS = {("AGEMAX", "PINF"), ("INDIC", "NA")}
# ACTSUB far above PLANSUB is a warning for review (skill plan §10).
ACTSUB_OVER_PLANSUB = 1.5
DEPENDENCIES = [  # (trigger parameter, trigger value, required parameters)
    ("ADDON", "Y", ["CURTRT"]),
    ("RANDOM", "Y", ["RANDQT"]),
    ("HLTSUBJI", "N", ["TDIGRP"]),
    ("STYPE", "INTERVENTIONAL", ["INTMODEL", "INTTYPE", "TRT"]),
]
DCUT_GROUP = "DCUT"
TSVAL_LIMIT = 200
ORIGINS = ("protocol", "registry", "user", "config", "default")


def split_text(value: str, limit: int = TSVAL_LIMIT) -> tuple[str, ...]:
    """SDTMIG v3.4 TS Assumption 4 (p.418) and §4.5.3.2 (p.55): split text over 200
    characters into TSVAL, TSVAL1, ... between words. The boundary space is dropped,
    so no part starts or ends with a blank (SAS V5 transport drops trailing blanks);
    the parts rejoin with one space. A word longer than the limit cannot be split.
    """
    parts = []
    while len(value) > limit:
        cut = value.rfind(" ", 0, limit + 1)
        if cut <= 0:
            raise ValueError("text over 200 characters has no word boundary")
        parts.append(value[:cut].rstrip())
        value = value[cut:].lstrip()
    return (*parts, value)


@dataclass(frozen=True)
class Finding:
    code: str
    tsparmcd: str
    message: str


class BuildError(ValueError):
    def __init__(self, findings: list[Finding]):
        self.findings = findings
        super().__init__(f"{len(findings)} QC error(s)")


@dataclass
class Row:
    tsparmcd: str
    tsparm: str
    tier: int
    tsval: str | None
    tsvalnf: str | None = None
    tsvalcd: str | None = None
    tsvcdref: str | None = None
    tsvcdver: str | None = None
    tsgrpid: str | None = None
    tsseq: int = 0
    status: str = "ok"
    origin: str | None = None  # protocol, registry, user, config or default
    registry_check: str | None = None
    page: str | None = None
    quote: str | None = None
    rule: str | None = None
    reasons: list[str] = field(default_factory=list)

    def flag(self, reason: str) -> None:
        self.status = "FLAG"
        self.reasons.append(reason)

    @property
    def parts(self) -> tuple[str, ...]:
        return split_text(self.tsval) if self.tsval else ()


@dataclass
class Dataset:
    studyid: str
    rows: list[Row]
    tier1_covered: int
    tier1_total: int
    ct: str = ""
    ct_subset: CTSubset | None = None

    @property
    def flags(self) -> int:
        return sum(r.status == "FLAG" for r in self.rows)

    @property
    def sources(self) -> str:
        """How many rows with a value came from where, e.g. 'protocol 45, registry 6'."""
        counts = Counter(r.origin for r in self.rows if r.tsval or r.tsvalnf)
        shown = [k for k in ORIGINS if k != "config" or counts[k]]
        return ", ".join(f"{k} {counts[k]}" for k in shown)

    @property
    def max_parts(self) -> int:
        return max((len(r.parts) for r in self.rows), default=1)


@dataclass(frozen=True)
class Supplied:
    """One value for a row, the Status to show, and who it came from."""

    value: ParamValue
    status: str
    origin: str


def origin_of(source: str) -> str:
    """The Notes status for a source text written by make_config.py."""
    if source.startswith("user answer"):
        return "user"
    if source.startswith("ClinicalTrials.gov"):
        return "registry"
    return "default" if source.startswith("default") else "config"


def config_values(config: StudyConfig) -> dict[str, list[Supplied]]:
    values: dict[str, list[Supplied]] = {}
    for key, code in CONFIG_PARAMETERS.items():
        raw = getattr(config, key)
        items = raw if isinstance(raw, list) else [] if raw is None else [str(raw)]
        source = config.sources.get(key, "study_config.yaml")
        for item in items:
            text, name = (item.id, item.reference) if key == "regid" else (item, None)
            rule = "card default" if source == "default" else source
            value = ParamValue(
                tsparmcd=code, tsval=text, reference=name, status="derived", rule=rule
            )
            values.setdefault(code, []).append(
                Supplied(value, origin_of(source), origin_of(source))
            )
    return values


def protocol_value(value: ParamValue) -> Supplied:
    return Supplied(value, value.status, "default" if value.status == "default" else "protocol")


def combine(protocol: list[Supplied], settings: list[Supplied]) -> list[Supplied]:
    """Precedence for one parameter: user, existing config, registry, protocol, default.

    A setting equal to the protocol's value keeps the protocol's page and quote; one that
    replaces it says so in the rule.
    """
    if not settings or not protocol:
        return settings or protocol
    if settings[0].origin == "default":
        return protocol
    stated = {p.value.tsval: p.value for p in protocol}
    chosen = {s.value.tsval for s in settings}
    replaced = [v for v in stated if v is not None and v not in chosen]
    code = settings[0].value.tsparmcd
    if code == "REGID" and settings[0].origin == "registry":
        # The registry lists its own number; other IDs the protocol states stay.
        kept, replaced = [p for p in protocol if p.value.tsval not in chosen], []
    else:
        kept = []
    result = []
    for item in settings:
        rule = item.value.rule
        if replaced:
            rule += f"; replaces protocol value {', '.join(replaced)}"
        same = stated.get(item.value.tsval)
        evidence = {"page": same.page, "quote": same.quote} if same else {}
        value = item.value.model_copy(update={"rule": rule, **evidence})
        result.append(Supplied(value, item.status, item.origin))
    return result + kept


def check_format(card: ParameterCard, value: str) -> str | None:
    if card.value_type == "duration" and not DURATION.match(value):
        return f"{value!r} is not an ISO 8601 duration"
    if card.value_type == "date":
        if not DATE.match(value):
            return f"{value!r} is not an ISO 8601 date"
        if len(value) == 10:
            try:
                date.fromisoformat(value)
            except ValueError:
                return f"{value!r} is not a calendar date"
    if card.value_type in NUMBER and not NUMBER[card.value_type].match(value):
        return f"{value!r} is not a non-negative {card.value_type}"
    return None


@dataclass(frozen=True)
class ExternalLookup:
    code: str | None = None
    version: str | None = None
    source: str | None = None
    problem: str | None = None  # why the row needs a human


def external_lookup(
    config: StudyConfig, lists: dict[str, CodeList], card: ParameterCard, value: ParamValue
) -> ExternalLookup:
    """A code the user typed in the config wins over the user's code list file."""
    if card.tsparmcd == "SPONSOR" and config.sponsor_duns:
        return ExternalLookup(config.sponsor_duns, source="study_config.yaml")
    for entry in config.external_codes.get(card.tsparmcd, []):
        if entry.tsval == value.tsval:
            return ExternalLookup(entry.code, entry.version, "study_config.yaml")
    codes = lists.get(card.dictionary)
    if codes is None or (card.tsparmcd == "COMPTRT" and value.tsval == PLACEBO):
        return ExternalLookup()
    entry, problem = codes.find(value.tsval)
    if entry is None:
        return ExternalLookup(problem=problem)
    words = rf"(?<!\w){re.escape(normalise(entry.term))}(?!\w)"
    if not re.search(words, normalise(value.quote or "")):
        problem = f"listed term {entry.term!r} is not in the protocol quote; confirm it fits"
    elif card.dictionary == "SNOMED" and not entry.version:
        problem = f"{codes.filename} gives no SNOMED version for TSVCDVER"
    version = entry.version if card.dictionary == "SNOMED" else None
    return ExternalLookup(entry.code, version, codes.filename, problem)


def load_lists(config: StudyConfig) -> dict[str, CodeList]:
    return {
        dictionary: read_list(
            file, dictionary, config.snomed_version if dictionary == "SNOMED" else None
        )
        for dictionary, key in LIST_FILES.items()
        if (file := getattr(config, key))
    }


def load_dictionaries(config: StudyConfig, cards, reference=REFERENCE, ct_file=None):
    """The user's CT file when there is one, otherwise the bundled release."""
    ct_file = ct_file or config.ct_file
    if ct_file is None:
        bundled = Dictionaries(reference)
        if config.ct_release and config.ct_release != bundled.release:
            message = f"CT {config.ct_release} is not bundled (only {bundled.release} is)."
            raise BuildError([Finding("CT_RELEASE", "", f"{message} {WHICH_FILE}")])
        return bundled
    codelists = {c.codelist for c in cards.values() if c.codelist}
    try:
        return Dictionaries(reference, load_ct(ct_file, codelists, config.ct_release))
    except CTFileError as exc:
        raise BuildError([Finding("CT_RELEASE", "", str(exc))]) from exc


def build(params: Params, config: StudyConfig, reference=REFERENCE, ct_file=None) -> Dataset:
    cards = {c.tsparmcd: c for c in load_cards(reference / "parameters.yaml")}
    profile = load_regulatory(reference / "fda-sdtcg-v6.3-clinical.json")
    dictionaries = load_dictionaries(config, cards, reference, ct_file)
    lists = load_lists(config)
    errors: list[Finding] = []

    def error(code: str, tsparmcd: str, message: str) -> None:
        errors.append(Finding(code, tsparmcd, message))

    if config.studyid and params.studyid and config.studyid != params.studyid:
        error("STUDYID", "", "study_config.yaml and params.json give different STUDYID")
    studyid = config.studyid or params.studyid
    if not studyid:
        error("STUDYID", "", "STUDYID is missing from study_config.yaml and params.json")
    for code in config.tier3:
        if code not in cards or cards[code].tier != 3:
            error("TIER3_ELECTION", code, "elected Tier 3 parameter has no Tier 3 card")
    allowed = {c for c, card in cards.items() if card.tier < 3} | set(config.tier3)

    stated: dict[str, list[Supplied]] = {}
    for value in params.values:
        if value.tsparmcd not in allowed:
            reason = "is Tier 3 and not elected in study_config.yaml tier3"
            if value.tsparmcd not in cards:
                reason = "has no parameter card"
            error("PARAMETER_NOT_ALLOWED", value.tsparmcd, f"{value.tsparmcd} {reason}")
            continue
        stated.setdefault(value.tsparmcd, []).append(protocol_value(value))
    settings = config_values(config)
    supplied = {
        code: combine(stated.get(code, []), settings.get(code, []))
        for code in dict.fromkeys([*stated, *settings])
    }

    rows: list[Row] = []
    for code, values in supplied.items():
        card = cards[code]
        if len(values) > 1 and not card.multiple:
            error("NOT_MULTIPLE", code, f"{code} allows one row; {len(values)} supplied")
        seen = set()
        for item in values:
            value = item.value
            row = Row(code, card.tsparm, card.tier, value.tsval, value.tsvalnf)
            row.tsgrpid, row.page, row.quote, row.rule = (
                value.tsgrpid, value.page, value.quote, value.rule
            )  # fmt: skip
            row.status, row.origin = item.status, item.origin
            if value.status == "flag":
                row.flag(value.flag_reason)
            if value.status == "default" and value.tsval != card.default:
                error("DEFAULT", code, f"default for {code} is {card.default!r}")
            if (value.tsgrpid, value.tsval) in seen:
                error("DUPLICATE", code, f"{value.tsval!r} is supplied twice")
            seen.add((value.tsgrpid, value.tsval))
            if value.tsvalnf is not None and (code, value.tsvalnf) not in NULL_FLAVORS:
                error("NULL_FLAVOR", code, f"TSVALNF {value.tsvalnf!r} has no versioned rule")
            if row.tsval is not None:
                if problem := check_format(card, row.tsval):
                    error("FORMAT", code, problem)
                found = external_lookup(config, lists, card, value)
                try:
                    coded = dictionaries.code(
                        card,
                        row.tsval,
                        external_code=found.code,
                        reference=value.reference,
                        version=found.version,
                    )
                except CodelistNotInRelease as exc:
                    row.flag(str(exc))
                    rows.append(row)
                    continue
                except CodeLookupError as exc:
                    error("CODE_LOOKUP", code, str(exc))
                    continue
                row.tsval, row.tsvalcd, row.tsvcdref, row.tsvcdver = (
                    coded.tsval, coded.tsvalcd, coded.tsvcdref, coded.tsvcdver
                )  # fmt: skip
                for reason in coded.flags:
                    row.flag(
                        {
                            "EXTERNAL_CODE_NOT_VERIFIED": f"{card.dictionary} code not verified",
                            "NO_RESPONSE_TERMINOLOGY": "No response terminology is pinned",
                        }.get(reason, reason)
                    )
                if found.problem:
                    row.flag(found.problem)
                if card.value_type == "external" and coded.tsvalcd and found.source:
                    row.rule = f"{row.rule + '; ' if row.rule else ''}code: {found.source}"
                try:
                    split_text(row.tsval)
                except ValueError as exc:
                    error("LONG_TEXT", code, str(exc))
            rows.append(row)

    present = {r.tsparmcd for r in rows}
    for card in cards.values():
        if card.tier == 1 and card.tsparmcd not in present:
            row = Row(card.tsparmcd, card.tsparm, 1, None)
            if card.source == "config" and card.default:
                row.tsval, row.status, row.rule = card.default, "default", "card default"
                row.origin = "default"
                try:
                    coded = dictionaries.code(card, card.default)
                except CodelistNotInRelease as exc:
                    row.flag(str(exc))
                except CodeLookupError as exc:
                    error("CODE_LOOKUP", card.tsparmcd, f"card default: {exc}")
                else:
                    row.tsval, row.tsvalcd, row.tsvcdref, row.tsvcdver = (
                        coded.tsval, coded.tsvalcd, coded.tsvcdref, coded.tsvcdver
                    )  # fmt: skip
                    for reason in coded.flags:
                        row.flag(reason)
            elif card.source == "config":
                row.flag("Missing from study_config.yaml")
            else:
                row.flag("Tier 1 parameter not supplied in params.json")
            rows.append(row)
    for key, reason in config.flags.items():
        for row in rows:
            if row.tsparmcd == CONFIG_PARAMETERS.get(key):
                row.flag(reason)
    if config.registry_file:
        checks = json.loads(config.registry_file.read_text(encoding="utf-8"))["checks"]
        for row in rows:
            values = [v for r in rows if r.tsparmcd == row.tsparmcd
                      for v in (r.tsval, r.tsvalnf) if v]  # fmt: skip
            row.registry_check = disagreement(checks.get(row.tsparmcd), values)
    qc_rows(rows, cards, params, dictionaries, errors)
    if errors:
        raise BuildError(errors)
    assign_order(rows)
    covered = {r.tsparmcd for r in rows if r.tier == 1 and r.status != "FLAG"}
    total = sum(p.flag == "Y" for p in profile.parameters)
    ct = f"CDISC CT {dictionaries.release} ({dictionaries.origin})"
    return Dataset(studyid, rows, len(covered), total, ct, dictionaries.subset)


def values_of(rows: list[Row], code: str) -> list[str]:
    return [r.tsval for r in rows if r.tsparmcd == code and r.tsval is not None]


def qc_rows(rows: list[Row], cards, params: Params, dictionaries, errors: list[Finding]) -> None:
    present = {r.tsparmcd for r in rows}
    for trigger, value, required in DEPENDENCIES:
        if value in values_of(rows, trigger):
            for code in required:
                if code not in present and code in cards:
                    row = Row(code, cards[code].tsparm, cards[code].tier, None)
                    row.flag(f"Required because {trigger} = {value}")
                    rows.append(row)
                    present.add(code)
    if "Y" in values_of(rows, "RANDOM") and "STRATFCT" not in present:
        for row in rows:
            if row.tsparmcd == "RANDOM":
                row.reasons.append("Randomized: confirm whether STRATFCT applies")
    narms = values_of(rows, "NARMS")
    if params.arms and narms and narms != [str(len(params.arms))]:
        errors.append(
            Finding("NARMS", "NARMS", f"NARMS {narms} but {len(params.arms)} arms were listed")
        )
    actsub, plansub = values_of(rows, "ACTSUB"), values_of(rows, "PLANSUB")
    if actsub and plansub and int(actsub[0]) > ACTSUB_OVER_PLANSUB * int(plansub[0]):
        for row in rows:
            if row.tsparmcd == "ACTSUB":
                row.flag(f"ACTSUB {actsub[0]} is far above PLANSUB {plansub[0]}")
    agemin = values_of(rows, "AGEMIN")
    if "Y" in values_of(rows, "PDSTIND") and agemin and re.fullmatch(r"P(\d+)Y", agemin[0]):
        if int(agemin[0][1:-1]) >= 18:
            for row in rows:
                if row.tsparmcd == "PDSTIND":
                    row.flag(f"PDSTIND = Y but AGEMIN = {agemin[0]}")
    dcut = [r for r in rows if r.tsparmcd in {"DCUTDTC", "DCUTDESC"} and r.tsval]
    if len(dcut) == 2 and dcut[0].tsparmcd != dcut[1].tsparmcd:
        if not any(r.tsgrpid for r in dcut):
            for row in dcut:
                row.tsgrpid = DCUT_GROUP  # sdTCG p.76: GRPID relates DCUTDTC to DCUTDESC
    for row in rows:
        card = cards[row.tsparmcd]
        if row.tsparmcd in dictionaries.labels:
            row.tsparm = dictionaries.labels[row.tsparmcd]
        else:
            row.flag(f"TSPARMCD is not in CT {dictionaries.release}")
        if card.value_type in {"codelist", "yn"} and card.codelist in dictionaries.missing:
            continue  # flagged above: the study's CT release has no such codelist
        if card.value_type in {"codelist", "yn"} and row.tsval:
            terms = {(t.code, t.value) for t in dictionaries.terms.get(card.codelist, [])}
            if not row.tsvalcd or not row.tsvcdref:
                errors.append(Finding("CODED_WITHOUT_CODE", row.tsparmcd, "CT value has no code"))
            elif (row.tsvalcd, row.tsval) not in terms:
                errors.append(
                    Finding("CODELIST", row.tsparmcd, f"{row.tsvalcd} is not in {card.codelist}")
                )
        for name in ("tsval", "tsvalcd", "tsvcdref", "tsvcdver", "tsgrpid", "tsparm"):
            text = getattr(row, name)
            if text is not None and (not text.strip() or text != text.strip()):
                errors.append(Finding("WHITESPACE", row.tsparmcd, f"{name.upper()} whitespace"))


def assign_order(rows: list[Row]) -> None:
    """TSSEQ counts within TSPARMCD in supplied order; rows sort by TSPARMCD, TSSEQ."""
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.tsparmcd] = counts.get(row.tsparmcd, 0) + 1
        row.tsseq = counts[row.tsparmcd]
    rows.sort(key=lambda r: (r.tsparmcd, r.tsseq))
