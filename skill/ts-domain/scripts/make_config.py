# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "openpyxl>=3.1,<4",
#     "pydantic>=2.10,<3",
#     "pyyaml>=6,<7",
# ]
# ///
"""Write study_config.yaml from the user's answers and the registry record.

    uv run --locked --script <skill_dir>/scripts/make_config.py \
      --out work/study_config.yaml --studyid ABC-123 --registry work/registry.json \
      [--ct-file "uploads/SDTM Terminology.txt"] [--sdtigver 3.4 --sdtmver 2.0] \
      [--cutoff-date 2026-06-30 --cutoff-desc "PRIMARY ANALYSIS"] [--duns 123456789]

Pass only what the user answered. For each field the first of these wins: the answer,
the existing study_config.yaml, the registry record, the default. Every line says where
its value came from. Exit 2: an answer is not valid; nothing is written and the errors
print as JSON.
"""

import argparse
import json
import os
import re
import shutil
import sys
from datetime import date
from pathlib import Path

import yaml
from registry import ongoing
from ts_codes import CodelistNotInRelease, CodeLookupError, Dictionaries
from ts_ct import WHICH_FILE, CTFileError, load_ct, write_subset
from ts_inputs import CONFIG_PARAMETERS, FILE_KEYS, StudyConfig, load_config
from ts_lists import LIST_FILES, read_list
from ts_reference import REFERENCE, load_cards, sha256_file

TEMPLATE = REFERENCE.parent / "templates/study_config.yaml"
DEFAULT_KEYS = ("sdtmver", "sdtigver", "tier3")
USER = "user answer"
DEFAULT = "default"
HAND_WRITTEN = "existing study_config.yaml"
BOOKKEEPING = ("file_sha256", "sources", "flags")
HEADER = """\
# Study settings, written by make_config.py. The comment on each line is the source of
# its value; `sources` repeats it for the build. Answer again to change a value.
"""


class AnswerError(ValueError):
    """The answers cannot be used; the message lists every problem."""


def empty(value) -> bool:
    return value is None or value == [] or value == {}


def full_date(text: str) -> bool:
    try:
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) and date.fromisoformat(text))
    except ValueError:
        return False


def answers(args: argparse.Namespace) -> dict:
    tier3 = [c.strip() for c in args.tier3.split(",") if c.strip()] if args.tier3 else None
    given = {
        "studyid": args.studyid,
        "sponsor_duns": args.duns,
        "dcutdtc": args.cutoff_date,
        "dcutdesc": args.cutoff_desc,
        "sdtmver": args.sdtmver,
        "sdtigver": args.sdtigver,
        "ct_release": args.ct_release,
        "ct_file": args.ct_file,
        "tier3": tier3,
        "snomed_file": args.snomed_file,
        "snomed_version": args.snomed_version,
        "unii_file": args.unii_file,
        "medrt_file": args.medrt_file,
    }
    return {key: value for key, value in given.items() if value is not None}


def check_answers(given: dict, cards: dict) -> list[str]:
    problems = []
    if "sponsor_duns" in given and not re.fullmatch(r"\d{9}", given["sponsor_duns"]):
        problems.append(f"D-U-N-S number {given['sponsor_duns']!r} is not 9 digits")
    if "dcutdtc" in given and not full_date(given["dcutdtc"]):
        problems.append(f"data cutoff {given['dcutdtc']!r} is not a date such as 2026-06-30")
    if "ct_release" in given and not full_date(given["ct_release"]):
        problems.append(f"CT release {given['ct_release']!r} is not a date such as 2026-09-25")
    for code in given.get("tier3", []):
        if code not in cards or cards[code].tier != 3:
            problems.append(f"{code} has no Tier 3 card")
    for key in FILE_KEYS:
        if key in given and not given[key].is_file():
            problems.append(f"{key}: {given[key]} does not exist")
    return problems


def registry_values(record: dict, cutoff: str | None) -> tuple[dict, dict]:
    """Config key -> value and source, from registry.json."""
    keys = {code: key for key, code in CONFIG_PARAMETERS.items()}
    values, sources = {}, {}
    for item in record["values"]:
        key, value = keys[item["tsparmcd"]], item["tsval"]
        if key == "regid":
            value = {"id": value, "reference": item["reference"]}
        if key in ("regid", "fcntry"):
            values.setdefault(key, []).append(value)
        else:
            values[key] = int(value) if key == "actsub" else value
        sources.setdefault(key, item["source"])
    if answer := ongoing(record["ongoing"], cutoff):
        values["ongosind"] = answer[0]
        sources["ongosind"] = f"{record['ongoing']['source']}; rule: {answer[1]}"
    return values, sources


def merge(given: dict, old: StudyConfig, record: dict | None) -> tuple[dict, dict, dict]:
    """Values, sources and flags. First wins: answer, existing config, registry, default."""
    defaults = yaml.safe_load(TEMPLATE.read_text(encoding="utf-8"))
    existing = {k: v for k, v in old if k not in BOOKKEEPING and not empty(v)}
    existing["regid"] = [r.model_dump(exclude_none=True) for r in old.regid]
    existing["external_codes"] = {
        code: [entry.model_dump(exclude_none=True) for entry in entries]
        for code, entries in old.external_codes.items()
    }
    from_registry, registry_sources = {}, {}
    if record:
        cutoff = given.get("dcutdtc", old.dcutdtc)
        from_registry, registry_sources = registry_values(record, cutoff)
        if old.sources.get("ongosind", "").startswith("ClinicalTrials.gov"):
            existing.pop("ongosind", None)  # depends on the cutoff, so work it out again
    values, sources, flags = {}, {}, {}
    for key in StudyConfig.model_fields:
        if key in BOOKKEEPING:
            continue
        if key in given:
            values[key], sources[key] = given[key], USER
        elif not empty(existing.get(key)):
            values[key], sources[key] = existing[key], old.sources.get(key, HAND_WRITTEN)
            if key in old.flags:
                flags[key] = old.flags[key]
        elif not empty(from_registry.get(key)):
            values[key], sources[key] = from_registry[key], registry_sources[key]
        elif key in DEFAULT_KEYS:
            values[key], sources[key] = defaults[key], DEFAULT
        else:
            values[key] = getattr(StudyConfig(), key)
    if sources.get("studyid") == USER:
        sources["studyid"] = "protocol ID, or the user's answer"
    for code, reason in (record or {}).get("flags", {}).items():
        key = next(k for k, c in CONFIG_PARAMETERS.items() if c == code)
        if empty(values[key]) or sources[key].startswith("ClinicalTrials.gov"):
            flags[key] = reason
    end, cutoff = values["sendtc"], values["dcutdtc"]
    if end and cutoff and end > cutoff:
        flags["sendtc"] = f"study end date {end} is after the data cutoff {cutoff}; confirm"
    else:
        flags.pop("sendtc", None)
    return values, sources, flags


def resolve_ct(values: dict, sources: dict, given: dict, cards: dict):
    """Read the CT file, set ct_release from it, and check the SDTM versions against it."""
    subset = None
    if values["ct_file"]:
        stated = given.get("ct_release") if "ct_file" in given else values["ct_release"]
        codelists = {c.codelist for c in cards.values() if c.codelist}
        subset = load_ct(values["ct_file"], codelists, stated)
    dictionaries = Dictionaries(REFERENCE, subset)
    if subset:
        name = subset.manifest["source_filename"]
        sources["ct_release"] = f"{name}, {subset.manifest['release_source']}"
    elif values["ct_release"] not in (None, dictionaries.release):
        message = f"CT {values['ct_release']} is not bundled (only {dictionaries.release} is)."
        raise CTFileError(f"{message} {WHICH_FILE}")
    else:
        sources["ct_release"] = f"{DEFAULT}: bundled with the skill"
    values["ct_release"] = dictionaries.release
    for key in ("sdtmver", "sdtigver"):
        try:
            dictionaries.lookup(cards[CONFIG_PARAMETERS[key]].codelist, values[key])
        except CodelistNotInRelease:
            pass  # the build flags the row
        except CodeLookupError as exc:
            raise AnswerError(f"{key}: {exc} (CT {dictionaries.release})") from exc
    return subset


def render(values: dict, sources: dict, flags: dict, hashes: dict) -> str:
    """One line per field, in the order of StudyConfig, as JSON values (valid YAML)."""
    lines = [HEADER.rstrip()]
    for key, value in values.items():
        note = "not given" if empty(value) else sources[key]
        lines.append(f"{key}: {json.dumps(value, ensure_ascii=False)}  # {note}")
    for name, content in (("file_sha256", hashes), ("sources", sources), ("flags", flags)):
        lines.append(f"{name}:" if content else f"{name}: {{}}")
        lines += [f"  {k}: {json.dumps(content[k], ensure_ascii=False)}" for k in sorted(content)]
    return "\n".join(lines) + "\n"


def relative(file: Path, folder: Path) -> str:
    try:
        return Path(os.path.relpath(file.resolve(), folder.resolve())).as_posix()
    except ValueError:  # another drive on Windows
        return file.resolve().as_posix()


def make(args: argparse.Namespace) -> tuple[str, dict, dict, list[str], object]:
    folder = args.out.parent
    cards = {c.tsparmcd: c for c in load_cards(REFERENCE / "parameters.yaml")}
    given = answers(args)
    old = load_config(args.out, verify_files=False) if args.out.exists() else StudyConfig()
    if args.registry:
        given["registry_file"] = args.registry
    if problems := check_answers(given, cards):
        raise AnswerError("; ".join(problems))
    for key, expected in old.file_sha256.items():
        file = getattr(old, key)
        if key not in given and not (file.is_file() and sha256_file(file) == expected):
            raise AnswerError(f"{key}: {file.name} changed or is missing since it was given; "
                              "give the file to use")  # fmt: skip
    registry_file = given.get("registry_file") or old.registry_file
    record = json.loads(registry_file.read_text(encoding="utf-8")) if registry_file else None
    values, sources, flags = merge(given, old, record)
    if registry_file:
        sources["registry_file"] = f"registry.py, {record['nct']}"
    subset = resolve_ct(values, sources, given, cards)
    for dictionary, key in LIST_FILES.items():
        if values[key]:
            read_list(values[key], dictionary)
    hashes = {}
    for key in FILE_KEYS:
        if values[key]:
            hashes[key] = sha256_file(values[key])
            values[key] = relative(values[key], folder)
    before = {k: v for k, v in old if k in given and k not in FILE_KEYS and not empty(v)}
    changes = [f"{k}: {v} -> {given[k]}" for k, v in before.items() if v != given[k]]
    return render(values, sources, flags, hashes), values, sources, changes, subset


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="Path of study_config.yaml")
    parser.add_argument("--studyid", help="STUDYID for every TS row")
    parser.add_argument("--ct-file", type=Path, help="SDTM Terminology file, .txt or .xlsx")
    parser.add_argument("--ct-release", help="Only when the CT file does not say its release")
    parser.add_argument("--snomed-file", type=Path, help="Terms and concept IDs, .csv or .xlsx")
    parser.add_argument("--snomed-version", help="Only when the SNOMED file has no version")
    parser.add_argument("--unii-file", type=Path, help="Substances and UNIIs, .csv or .xlsx")
    parser.add_argument("--medrt-file", type=Path, help="Classes and MED-RT codes, .csv or .xlsx")
    parser.add_argument("--sdtigver", help="SDTMIG version, a CT term such as 3.4")
    parser.add_argument("--sdtmver", help="SDTM version, a CT term such as 2.0")
    parser.add_argument("--cutoff-date", help="Data cutoff, YYYY-MM-DD")
    parser.add_argument("--cutoff-desc", help="Purpose of the cutoff, e.g. PRIMARY ANALYSIS")
    parser.add_argument("--duns", help="Sponsor's 9-digit D-U-N-S number")
    parser.add_argument("--registry", type=Path, help="registry.json from registry.py")
    parser.add_argument("--tier3", help="Tier 3 parameters to produce, separated by commas")
    args = parser.parse_args(argv)
    try:
        text, values, sources, changes, subset = make(args)
    except (ValueError, KeyError, OSError) as exc:  # includes pydantic and CT file errors
        print(json.dumps({"errors": [{"code": "ANSWER", "message": str(exc)}]}, indent=2))
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.out.exists() and not load_config(args.out, verify_files=False).sources:
        shutil.copyfile(args.out, args.out.with_suffix(".yaml.bak"))  # keep hand-written notes
    args.out.write_text(text, encoding="utf-8")
    for key, source in sources.items():
        print(f"{key}: {json.dumps(values[key], ensure_ascii=False)}  ({source})")
    for change in changes:
        print(f"Changed {change}")
    if subset:
        print(f"Terms to choose from: {write_subset(subset, args.out.parent / 'ct')}")
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
