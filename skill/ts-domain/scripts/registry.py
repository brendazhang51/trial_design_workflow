# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "openpyxl>=3.1,<4",
#     "pydantic>=2.10,<3",
#     "pyyaml>=6,<7",
# ]
# ///
"""Read a study's ClinicalTrials.gov record (API v2) and propose TS values from it.

    uv run --locked --script <skill_dir>/scripts/registry.py \
      --nct NCT01234567 --out work/registry.json
    ... --org-id "ABC-123" --out work/registry.json          # sends the sponsor's ID out
    ... --registry-file saved.json --out work/registry.json  # no network

Exit 0: registry.json and registry-raw.json (the API's exact answer) are written.
Exit 2: no usable record; nothing is written and the reason prints as JSON. The study
can still be built: rows the registry would have filled are flagged.

This is the only script of the skill that uses the network. It sends the NCT number,
or the sponsor's protocol ID with --org-id, and nothing else.
"""

import argparse
import hashlib
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from http.client import HTTPException
from pathlib import Path

from ts_codes import CodeLookupError, Dictionaries, normalise

API = "https://clinicaltrials.gov/api/v2/studies"
TIMEOUT = 30
NCT = re.compile(r"NCT\d{8}")
FULL_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
OFFLINE = (
    "Save the record from https://clinicaltrials.gov/api/v2/studies/<NCT number> in a browser "
    "and give it with --registry-file, or go on without it: the affected rows are flagged."
)
SSTDTC_FLAG = (
    "registry start date is not the earliest informed-consent date (sdTCG 4.1.1.3); "
    "confirm with DM.RFICDTC"
)
# Registry secondary-ID types that are registries -> DICTNAM (C66788) term.
SECONDARY_REGISTRIES = {"EUDRACT_NUMBER": "EudraCT", "CTIS": "CTIS"}
ENDED = {"COMPLETED", "TERMINATED", "WITHDRAWN"}
RUNNING = {"RECRUITING", "ACTIVE_NOT_RECRUITING", "ENROLLING_BY_INVITATION", "NOT_YET_RECRUITING"}

# Registry value -> CT terms that agree with it. The registry has no phase 2a/2b/3b.
PHASES = {
    "NA": ["NOT APPLICABLE"],
    "EARLY_PHASE1": ["EARLY PHASE I"],
    "PHASE1": ["PHASE I TRIAL", "PHASE IA TRIAL", "PHASE IB TRIAL"],
    "PHASE1/PHASE2": ["PHASE I/II TRIAL"],
    "PHASE2": ["PHASE II TRIAL", "PHASE IIA TRIAL", "PHASE IIB TRIAL"],
    "PHASE2/PHASE3": ["PHASE II/III TRIAL"],
    "PHASE3": ["PHASE III TRIAL", "PHASE IIIA TRIAL", "PHASE IIIB TRIAL"],
    "PHASE4": ["PHASE IV TRIAL"],
}
MASKING = {  # the registry counts masked roles; CT names the schema
    "NONE": ["OPEN LABEL"],
    "SINGLE": ["SINGLE BLIND", "OBSERVER BLIND"],
    "DOUBLE": ["DOUBLE BLIND", "OBSERVER BLIND"],
    "TRIPLE": ["DOUBLE BLIND"],
    "QUADRUPLE": ["DOUBLE BLIND"],
}
ALLOCATION = {"RANDOMIZED": ["Y"], "NON_RANDOMIZED": ["N"], "NA": ["N"]}
MODELS = {
    "SINGLE_GROUP": ["SINGLE GROUP"],
    "PARALLEL": ["PARALLEL"],
    "CROSSOVER": ["CROSS-OVER"],
    "FACTORIAL": ["FACTORIAL"],
    "SEQUENTIAL": ["SEQUENTIAL"],
}
SEXES = {"ALL": ["BOTH"], "FEMALE": ["F"], "MALE": ["M"]}
AGE_UNITS = {"Year": "Y", "Month": "M", "Week": "W", "Day": "D"}


class RegistryError(RuntimeError):
    """No usable registry record; the message says what to do instead."""


def get(url: str) -> bytes:
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        if exc.code in {400, 404}:
            raise RegistryError(f"ClinicalTrials.gov has no such study ({exc.code}).") from exc
        raise RegistryError(f"ClinicalTrials.gov answered {exc.code}. {OFFLINE}") from exc
    except (OSError, HTTPException) as exc:  # URLError, timeouts, no network, blocked by a firewall
        raise RegistryError(f"ClinicalTrials.gov cannot be reached ({exc}). {OFFLINE}") from exc


def parse(raw: bytes) -> dict:
    try:
        content = json.loads(raw)
    except ValueError as exc:
        raise RegistryError(f"The registry answer is not JSON. {OFFLINE}") from exc
    if not isinstance(content, dict):
        raise RegistryError(f"The registry answer is not a JSON object. {OFFLINE}")
    return content


def match_org_id(search: dict, org_id: str) -> str:
    """The one study whose own or secondary ID is exactly org_id."""
    matches = set()
    for study in search.get("studies", []):
        identity = study.get("protocolSection", {}).get("identificationModule", {})
        ids = [identity.get("orgStudyIdInfo", {}), *identity.get("secondaryIdInfos", [])]
        if org_id.strip() in {str(i.get("id", "")).strip() for i in ids}:
            matches.add(identity["nctId"])
    if search.get("nextPageToken") or len(matches) > 1:
        raise RegistryError(f"{org_id!r} is ambiguous on ClinicalTrials.gov; give the NCT number.")
    if not matches:
        raise RegistryError(f"{org_id!r} is not found on ClinicalTrials.gov.")
    return matches.pop()


def fetch_nct(nct: str) -> bytes:
    if not NCT.fullmatch(nct):
        raise RegistryError(f"{nct!r} is not an NCT number (NCT and 8 digits).")
    raw = get(f"{API}/{nct}")
    identity = parse(raw).get("protocolSection", {}).get("identificationModule", {})
    if identity.get("nctId") != nct:
        raise RegistryError(f"{nct} now points to {identity.get('nctId')}; confirm the number.")
    return raw


def find_org_id(org_id: str) -> str:
    query = {"query.id": org_id, "fields": "NCTId,OrgStudyId,SecondaryId", "pageSize": 100}
    return match_org_id(parse(get(f"{API}?{urllib.parse.urlencode(query)}")), org_id)


def actual_full_date(struct: dict) -> str | None:
    day = struct.get("date", "")
    return day if struct.get("type") == "ACTUAL" and FULL_DATE.fullmatch(day) else None


def ongoing(facts: dict, cutoff: str | None) -> tuple[str, str] | None:
    """ONGOSIND and the rule used, or None when the registry does not settle it."""
    status, end = facts.get("status"), facts.get("completion", {})
    if cutoff is None:
        if status in ENDED:
            return "N", f"overallStatus {status}"
        return ("Y", f"overallStatus {status}") if status in RUNNING else None
    if status == "WITHDRAWN":
        return "N", "overallStatus WITHDRAWN (no subject enrolled)"
    if status not in ENDED | RUNNING:
        return None
    if end.get("type") != "ACTUAL":
        if status in ENDED:
            return None  # ended, but the record does not say when
        return "Y", f"no actual completion date; cutoff {cutoff}"
    day = end["date"]
    if len(day) < 10 and cutoff.startswith(day):
        return None  # completed in the cutoff's month; the day is unknown
    answer = "Y" if day > cutoff[: len(day)] else "N"
    return answer, f"actual completion date {day}, cutoff {cutoff}"


def iso_age(text: str) -> str | None:
    match = re.fullmatch(r"(\d+) (Year|Month|Week|Day)s?", text)
    return f"P{match[1]}{AGE_UNITS[match[2]]}" if match else None


def checks(protocol: dict) -> dict[str, dict]:
    """TSPARMCD -> what the registry says and the TS values that agree with it."""
    design = protocol.get("designModule", {})
    info = design.get("designInfo", {})
    who = protocol.get("eligibilityModule", {})
    found = {}

    def add(code: str, says, accept: list[str] | None) -> None:
        if says and accept:
            found[code] = {"registry": str(says), "accept": accept}

    phases = "/".join(design.get("phases", []))
    add("TPHASE", phases, PHASES.get(phases))
    masking = info.get("maskingInfo", {}).get("masking")
    add("TBLIND", masking, MASKING.get(masking))
    add("RANDOM", info.get("allocation"), ALLOCATION.get(info.get("allocation")))
    add("INTMODEL", info.get("interventionModel"), MODELS.get(info.get("interventionModel")))
    enrollment = design.get("enrollmentInfo", {})
    if enrollment.get("type") == "ESTIMATED":
        add("PLANSUB", enrollment.get("count"), [str(enrollment.get("count"))])
    if who:
        low, high = who.get("minimumAge"), who.get("maximumAge")
        if low and (age := iso_age(low)):
            add("AGEMIN", low, [age])
        if not high:
            add("AGEMAX", "no maximum age", ["PINF"])
        elif age := iso_age(high):
            add("AGEMAX", high, [age])
    add("SEXPOP", who.get("sex"), SEXES.get(who.get("sex")))
    if isinstance(healthy := who.get("healthyVolunteers"), bool):
        says = "accepts healthy volunteers" if healthy else "no healthy volunteers"
        add("HLTSUBJI", says, ["Y" if healthy else "N"])
    sponsor = protocol.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {}).get("name")
    add("SPONSOR", sponsor, [sponsor])
    arms = len(protocol.get("armsInterventionsModule", {}).get("armGroups", []))
    add("NARMS", f"{arms} arm groups" if arms else None, [str(arms)])
    return found


def disagreement(check: dict | None, values: list[str]) -> str | None:
    """The note for the Notes sheet when no TS value agrees with the registry."""
    if not check or not values:
        return None
    accepted = {normalise(v) for v in check["accept"]}
    if accepted & {normalise(v) for v in values}:
        return None
    return f"registry: {check['registry']}"


def propose(study: dict, retrieved: str, dictionaries: Dictionaries) -> dict:
    protocol = study.get("protocolSection") or {}
    identity = protocol.get("identificationModule") or {}
    nct = identity.get("nctId")
    if not nct:
        raise RegistryError(f"The file is not a ClinicalTrials.gov study record. {OFFLINE}")
    status, design = protocol.get("statusModule", {}), protocol.get("designModule", {})
    values, flags = [], {}

    def source(path: str) -> str:
        return f"ClinicalTrials.gov {nct}, field {path}, {retrieved}"

    def add(code: str, value: str, path: str, **extra) -> None:
        values.append({"tsparmcd": code, "tsval": value, "source": source(path), **extra})

    add("REGID", nct, "identificationModule.nctId", reference="ClinicalTrials.gov")
    for other in identity.get("secondaryIdInfos", []):
        if name := SECONDARY_REGISTRIES.get(other.get("type")):
            add("REGID", other["id"], "identificationModule.secondaryIdInfos", reference=name)
    locations = protocol.get("contactsLocationsModule", {}).get("locations", [])
    codes, unmapped = set(), []
    for country in sorted({place["country"] for place in locations if place.get("country")}):
        try:
            codes.add(dictionaries.country(country)[0])
        except CodeLookupError:
            unmapped.append(country)
    for code in sorted(codes):
        add("FCNTRY", code, "contactsLocationsModule.locations.country")
    if unmapped:
        names = ", ".join(unmapped)
        flags["FCNTRY"] = f"registry country not in the pinned ISO 3166 list: {names}"
    enrollment = design.get("enrollmentInfo", {})
    if enrollment.get("type") == "ACTUAL" and enrollment.get("count") is not None:
        add("ACTSUB", str(enrollment["count"]), "designModule.enrollmentInfo.count")
    if end := actual_full_date(status.get("completionDateStruct", {})):
        add("SENDTC", end, "statusModule.completionDateStruct")
    if start := actual_full_date(status.get("startDateStruct", {})):
        add("SSTDTC", start, "statusModule.startDateStruct")
        flags["SSTDTC"] = SSTDTC_FLAG
    return {
        "schema_version": "1",
        "nct": nct,
        "retrieved": retrieved,
        "last_update": status.get("lastUpdatePostDateStruct", {}).get("date"),
        "values": values,
        "flags": flags,
        "ongoing": {
            "status": status.get("overallStatus"),
            "completion": status.get("completionDateStruct", {}),
            "source": source("statusModule.overallStatus, completionDateStruct"),
        },
        "checks": checks(protocol),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--nct", help="NCT number")
    which.add_argument("--org-id", help="Sponsor's protocol ID; it is sent to ClinicalTrials.gov")
    which.add_argument("--registry-file", type=Path, help="Saved API answer; no network")
    parser.add_argument("--out", type=Path, required=True, help="Path of registry.json")
    args = parser.parse_args(argv)
    try:
        if args.registry_file:
            raw = args.registry_file.read_bytes()
            retrieved = f"saved file {args.registry_file.name}"
        else:
            raw = fetch_nct(args.nct or find_org_id(args.org_id))
            retrieved = f"retrieved {date.today().isoformat()}"
        result = propose(parse(raw), retrieved, Dictionaries())
    except (RegistryError, OSError, AttributeError, KeyError, TypeError) as exc:
        message = str(exc)
        if isinstance(exc, AttributeError | KeyError | TypeError):
            message = f"The registry record does not have the expected structure. {OFFLINE}"
        print(json.dumps({"errors": [{"code": "REGISTRY", "message": message}]}, indent=2))
        return 2
    result["raw_sha256"] = hashlib.sha256(raw).hexdigest()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.with_name(f"{args.out.stem}-raw.json").write_bytes(raw)
    content = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    args.out.write_text(content, encoding="utf-8")
    print(f"{result['nct']} ({retrieved}, record updated {result['last_update']}) -> {args.out}")
    for value in result["values"]:
        print(f"{value['tsparmcd']}: {value['tsval']}")
    for code, reason in result["flags"].items():
        print(f"{code} flag: {reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
