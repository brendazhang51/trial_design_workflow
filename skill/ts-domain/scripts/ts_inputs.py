"""Inputs to build_ts.py: the model's params.json and the optional study_config.yaml.

params.json holds one entry per TS value the agent chose, with its evidence.
study_config.yaml holds study-level values a protocol cannot give (skill plan §7).
"""

import json
from pathlib import Path
from typing import Literal

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)
from ts_reference import sha256_file

TEXT = r"^\S(.*\S)?$"  # no leading/trailing whitespace, not whitespace-only


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class ParamValue(Model):
    tsparmcd: str = Field(pattern=r"^[A-Z][A-Z0-9]{0,7}$")
    tsval: str | None = Field(default=None, pattern=TEXT)
    tsvalnf: str | None = None
    tsgrpid: str | None = Field(default=None, pattern=TEXT)
    status: Literal["ok", "derived", "default", "flag"]
    page: str | None = Field(default=None, pattern=TEXT)
    quote: str | None = Field(default=None, pattern=TEXT)
    rule: str | None = Field(default=None, pattern=TEXT)
    flag_reason: str | None = Field(default=None, pattern=TEXT)
    external_code: str | None = Field(default=None, pattern=TEXT)
    code_source: str | None = Field(default=None, pattern=TEXT)
    reference: str | None = Field(default=None, pattern=TEXT)
    version: str | None = Field(default=None, pattern=TEXT)

    @field_validator("quote", mode="before")
    @classmethod
    def quote_on_one_line(cls, quote):
        return " ".join(quote.split()) if isinstance(quote, str) else quote

    @model_validator(mode="after")
    def evidence(self):
        name = self.tsparmcd
        if self.status == "ok" and not (self.page and self.quote):
            raise ValueError(f"{name}: status ok needs the protocol page and quote")
        if self.status == "derived" and not self.rule:
            raise ValueError(f"{name}: status derived needs the rule")
        if self.status == "flag" and not self.flag_reason:
            raise ValueError(f"{name}: status flag needs flag_reason")
        if self.tsval is None and self.tsvalnf is None and self.status != "flag":
            raise ValueError(f"{name}: TSVAL can only be null when TSVALNF is populated")
        if self.tsval is not None and self.tsvalnf is not None:
            raise ValueError(f"{name}: TSVALNF is populated only when TSVAL is null")
        if self.external_code or self.code_source or self.version:
            raise ValueError(
                f"{name}: codes are not accepted in params.json; they come from the user's "
                "code list file or external_codes in study_config.yaml"
            )
        return self


class Params(Model):
    schema_version: Literal["1"]
    studyid: str | None = Field(default=None, pattern=TEXT)
    protocol: str | None = Field(default=None, description="Protocol file name")
    arms: list[str] = Field(default_factory=list, description="Planned arms the agent listed")
    values: list[ParamValue]


class ExternalCode(Model):
    tsval: str = Field(pattern=TEXT)
    code: str = Field(pattern=TEXT)
    version: str | None = None


class RegistryId(Model):
    id: str = Field(pattern=TEXT)
    reference: str | None = Field(default=None, description="DICTNAM name; not needed for NCT")

    @model_validator(mode="before")
    @classmethod
    def plain_id(cls, value):
        return {"id": value} if isinstance(value, str) else value


class StudyConfig(Model):
    studyid: str | None = Field(default=None, pattern=TEXT)
    sponsor_duns: str | None = None
    regid: list[RegistryId] = Field(default_factory=list)
    fcntry: list[str] = Field(default_factory=list)
    sstdtc: str | None = None
    sendtc: str | None = None
    dcutdtc: str | None = None
    dcutdesc: str | None = None
    actsub: int | None = Field(default=None, ge=0)
    ongosind: Literal["Y", "N"] | None = None
    pipind: Literal["Y", "N"] | None = None
    pdpstind: Literal["Y", "N"] | None = None
    sdtmver: str | None = None
    sdtigver: str | None = None
    sprefid: str | None = None
    ctaug: list[str] = Field(default_factory=list)
    fdatchsp: list[str] = Field(default_factory=list)
    ct_release: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    ct_file: Path | None = None
    tier3: list[str] = Field(default_factory=list)
    external_codes: dict[str, list[ExternalCode]] = Field(default_factory=dict)
    snomed_file: Path | None = None
    snomed_version: str | None = Field(default=None, pattern=TEXT)
    unii_file: Path | None = None
    medrt_file: Path | None = None
    dm_path: None = Field(default=None, description="DM derivation is not implemented yet")
    registry_file: Path | None = None
    # Written by make_config.py: key -> file hash, source of the value, reason to flag it.
    file_sha256: dict[str, str] = Field(default_factory=dict)
    sources: dict[str, str] = Field(default_factory=dict)
    flags: dict[str, str] = Field(default_factory=dict)


# Config keys that name a file, by a path from the config's folder.
FILE_KEYS = ("ct_file", "snomed_file", "unii_file", "medrt_file", "registry_file")

# Config key -> TSPARMCD for config-sourced cards (skill plan §7).
CONFIG_PARAMETERS = {
    "actsub": "ACTSUB",
    "sstdtc": "SSTDTC",
    "sendtc": "SENDTC",
    "dcutdtc": "DCUTDTC",
    "dcutdesc": "DCUTDESC",
    "ongosind": "ONGOSIND",
    "pipind": "PIPIND",
    "pdpstind": "PDPSTIND",
    "sdtmver": "SDTMVER",
    "sdtigver": "SDTIGVER",
    "sprefid": "SPREFID",
    "fcntry": "FCNTRY",
    "ctaug": "CTAUG",
    "fdatchsp": "FDATCHSP",
    "regid": "REGID",
}


def load_params(path: Path) -> tuple[Params, list[tuple[str, str]]]:
    """The valid entries, and (parameter, problem) for each invalid one.

    Setting invalid entries aside lets the other checks run, so one build reports
    every error. A problem outside `values` still raises ValidationError.
    """
    raw = json.loads(path.read_text(encoding="utf-8"))
    try:
        return Params.model_validate(raw), []
    except ValidationError as exc:
        errors = exc.errors()
        if any(len(e["loc"]) < 2 or e["loc"][0] != "values" for e in errors):
            raise
    problems = []
    for error in errors:
        entry = raw["values"][error["loc"][1]]
        name = entry.get("tsparmcd") if isinstance(entry, dict) else None
        where = ".".join(str(part) for part in error["loc"])
        problems.append((str(name or ""), f"{where}: {error['msg']}"))
    invalid = {e["loc"][1] for e in errors}
    valid = [entry for i, entry in enumerate(raw["values"]) if i not in invalid]
    return Params.model_validate({**raw, "values": valid}), problems


def check_files(config: StudyConfig) -> None:
    """Every file with a recorded hash is still there and unchanged."""
    for key, expected in config.file_sha256.items():
        file = getattr(config, key, None)
        if key not in FILE_KEYS or file is None:
            raise ValueError(f"file_sha256 names {key}, which is not a file in this config")
        if not file.is_file():
            raise ValueError(f"{key}: {file.name} is missing; put it back or give another file")
        if sha256_file(file) != expected:
            raise ValueError(
                f"{key}: {file.name} changed since study_config.yaml was written; "
                "run make_config.py again with the file to use"
            )


def load_config(path: Path | None, verify_files: bool = True) -> StudyConfig:
    if path is None:
        return StudyConfig()
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    # YAML reads 2026-01-12 as a date; TS values are ISO 8601 text.
    for key in ("sstdtc", "sendtc", "dcutdtc", "ct_release"):
        if raw.get(key) is not None:
            raw[key] = str(raw[key])
    for key in ("sdtmver", "sdtigver"):
        if isinstance(raw.get(key), float | int):
            raise ValueError(f"{key} must be quoted text, e.g. '2.0'")
    for key in FILE_KEYS:
        if raw.get(key):  # relative to the config file, so a study folder can move
            raw[key] = path.parent / raw[key]
    config = StudyConfig.model_validate(raw)
    if verify_files:
        check_files(config)
    return config
