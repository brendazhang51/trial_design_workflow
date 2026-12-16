"""Inputs to build_ts.py: the model's params.json and the optional study_config.yaml.

params.json holds one entry per TS value Claude chose, with its evidence.
study_config.yaml holds study-level values a protocol cannot give (skill plan §7).
"""

import json
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

TEXT = r"^\S(.*\S)?$"  # no leading/trailing whitespace, not whitespace-only


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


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
        if self.external_code and not self.code_source:
            raise ValueError(f"{name}: an external code needs code_source (exact lookup URL)")
        return self


class Params(Model):
    schema_version: Literal["1"]
    studyid: str | None = Field(default=None, pattern=TEXT)
    protocol: str | None = Field(default=None, description="Protocol file name")
    arms: list[str] = Field(default_factory=list, description="Planned arms Claude listed")
    values: list[ParamValue]


class ExternalCode(Model):
    tsval: str = Field(pattern=TEXT)
    code: str = Field(pattern=TEXT)
    version: str | None = None


class StudyConfig(Model):
    studyid: str | None = Field(default=None, pattern=TEXT)
    sponsor_duns: str | None = None
    regid: list[str] = Field(default_factory=list)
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
    ct_release: str | None = None
    tier3: list[str] = Field(default_factory=list)
    external_codes: dict[str, list[ExternalCode]] = Field(default_factory=dict)
    dm_path: None = Field(default=None, description="DM derivation is not implemented yet")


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


def load_params(path: Path) -> Params:
    return Params.model_validate(json.loads(path.read_text(encoding="utf-8")))


def load_config(path: Path | None) -> StudyConfig:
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
    return StudyConfig.model_validate(raw)
