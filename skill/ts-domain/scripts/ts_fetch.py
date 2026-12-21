"""Get the CT subset for a CDISC SDTM CT release the skill does not bundle.

The skill bundles one release (reference/ct/). For any other release named in
study_config.yaml `ct_release`, this module:

1. uses the cached subset if present and its hash still matches its manifest;
2. otherwise reads a source file the user gave (`--ct-file`), or downloads the
   dated NCI EVS release file, checks that it is that release, keeps only the
   codelists the parameter cards need, and caches the subset with a manifest.

No model is involved: the release date fixes the file. Nothing is fuzzy-matched,
and a release that cannot be verified is refused.
"""

import csv
import io
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from ts_reference import sha256_file

CACHE = Path(os.environ.get("TS_DOMAIN_CACHE", Path.home() / ".cache" / "ts-domain")) / "ct"
# Dated archive files on NCI EVS. Tried in order. TS_DOMAIN_CT_URL replaces the
# list (one template with {release}), e.g. for a company mirror or for tests.
URL_TEMPLATES = (
    "https://evs.nci.nih.gov/ftp1/CDISC/SDTM/Archive/SDTM%20Terminology%20{release}.txt",
)
STRUCTURAL = {"C66738", "C67152", "C66788"}  # TSPARMCD, TSPARM, DICTNAM
CT_COLUMNS = [
    "codelist",
    "codelist_name",
    "extensible",
    "code",
    "submission_value",
    "synonyms",
    "preferred_term",
]
HEADER = {  # NCI EVS column name -> our key
    "Code": "code",
    "Codelist Code": "codelist",
    "Codelist Extensible (Yes/No)": "extensible",
    "Codelist Name": "codelist_name",
    "CDISC Submission Value": "value",
    "CDISC Synonym(s)": "synonyms",
    "NCI Preferred Term": "preferred_term",
}
RELEASE = re.compile(r"\d{4}-\d{2}-\d{2}")
TIMEOUT = 60


class CTFetchError(RuntimeError):
    """The release could not be obtained or verified; the message says what to do."""


@dataclass(frozen=True)
class CTSubset:
    release: str
    csv_path: Path
    manifest: dict

    @property
    def missing(self) -> list[str]:
        return self.manifest["missing_codelists"]


def manual_help(release: str) -> str:
    return (
        f"Download 'SDTM Terminology {release}' (.txt or .xlsx) from NCI EVS "
        "(https://evs.nci.nih.gov/ftp1/CDISC/SDTM/Archive/) or the CDISC Library, "
        "then run build_ts.py again with --ct-file <that file>."
    )


def templates() -> tuple[str, ...]:
    override = os.environ.get("TS_DOMAIN_CT_URL")
    return (override,) if override else URL_TEMPLATES


def _rows_txt(path: Path) -> tuple[list[dict], str | None]:
    text = path.read_text(encoding="utf-8-sig")
    reader = csv.DictReader(io.StringIO(text), delimiter="\t")
    return list(reader), None


def _rows_xlsx(path: Path) -> tuple[list[dict], str | None]:
    from openpyxl import load_workbook

    sheet = load_workbook(path, read_only=True)["Terminology"]
    rows = sheet.iter_rows(values_only=True)
    header = [str(h) if h is not None else "" for h in next(rows)]
    records = [dict(zip(header, r, strict=False)) for r in rows]
    # Some workbooks carry the release in a last column, e.g. "SDTM CT 2026-09-25".
    stated = {str(r.get(header[-1]) or "") for r in records if r.get(header[-1])}
    found = {m.group() for s in stated if (m := RELEASE.search(s))}
    return records, found.pop() if len(found) == 1 else None


def read_source(path: Path) -> tuple[list[dict], str | None]:
    """Rows keyed as in HEADER, and the release the file itself states (if any)."""
    raw, stated = (_rows_xlsx if path.suffix.lower() == ".xlsx" else _rows_txt)(path)
    if not raw or not set(HEADER) <= set(raw[0]):
        missing = sorted(set(HEADER) - set(raw[0] if raw else {}))
        raise CTFetchError(f"{path.name} is not an NCI EVS SDTM Terminology file "
                           f"(missing columns: {', '.join(missing)})")  # fmt: skip
    rows = [{key: (r.get(col) or "").strip() for col, key in HEADER.items()} for r in raw]
    return rows, stated


def verify_release(release: str, path: Path, stated: str | None, url: str | None) -> str:
    """Return how the release was verified; refuse a file that cannot be tied to it."""
    if stated:
        if stated != release:
            raise CTFetchError(f"{path.name} is CT {stated}, not the requested {release}")
        return "release stated inside the file"
    if url and release in url:
        return f"dated NCI EVS URL {url}"
    named = RELEASE.findall(path.name)
    if named == [release]:
        return "release date in the file name"
    raise CTFetchError(
        f"Cannot confirm that {path.name} is CT {release}: the file states no release "
        f"and its name has no date. Rename it to include {release} or use the dated file."
    )


def subset(rows: list[dict], codelists: set[str]) -> tuple[list[dict], list[str]]:
    headers = {r["code"]: r for r in rows if not r["codelist"]}
    keep = []
    for r in rows:
        if r["codelist"] in codelists:
            head = headers.get(r["codelist"], {})
            keep.append({
                "codelist": r["codelist"],
                "codelist_name": r["codelist_name"] or head.get("codelist_name", ""),
                "extensible": head.get("extensible") or r["extensible"],
                "code": r["code"],
                "submission_value": r["value"],
                "synonyms": r["synonyms"],
                "preferred_term": r["preferred_term"],
            })  # fmt: skip
    present = {r["codelist"] for r in keep}
    absent = STRUCTURAL - present
    if absent:
        raise CTFetchError(f"CT file lacks the TS structural codelists {sorted(absent)}")
    keep.sort(key=lambda r: (r["codelist"], r["submission_value"], r["code"]))
    return keep, sorted(codelists - present)


def download(release: str, folder: Path) -> tuple[Path, str]:
    errors = []
    for template in templates():
        url = template.format(release=release)
        target = folder / f"SDTM Terminology {release}{Path(url).suffix or '.txt'}"
        try:
            with urllib.request.urlopen(url, timeout=TIMEOUT) as response:
                target.write_bytes(response.read())
            return target, url
        except (urllib.error.URLError, OSError, ValueError) as exc:
            errors.append(f"{url}: {exc}")
    raise CTFetchError(f"Could not download CT {release} ({'; '.join(errors)}). "
                       + manual_help(release))  # fmt: skip


def _write_csv(path: Path, rows: list[dict]) -> None:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CT_COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    path.write_text(buffer.getvalue(), encoding="utf-8")


def cached(release: str, codelists: set[str], cache: Path = CACHE) -> CTSubset | None:
    csv_path, manifest_path = cache / f"sdtm-ct-{release}.csv", cache / f"sdtm-ct-{release}.json"
    if not (csv_path.exists() and manifest_path.exists()):
        return None
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if sha256_file(csv_path) != manifest["sha256"]:
        raise CTFetchError(f"Cached CT {release} does not match its manifest; delete "
                           f"{csv_path} and {manifest_path} and run again.")  # fmt: skip
    if not codelists <= set(manifest["codelists"]) | set(manifest["missing_codelists"]):
        return None  # cards need more codelists than were cached: rebuild
    return CTSubset(release, csv_path, manifest)


def ensure_ct(
    release: str,
    codelists: set[str],
    ct_file: Path | None = None,
    cache: Path = CACHE,
) -> CTSubset:
    if not RELEASE.fullmatch(release):
        raise CTFetchError(f"ct_release {release!r} must be a date such as 2025-03-28")
    codelists = codelists | STRUCTURAL
    if ct_file is None and (hit := cached(release, codelists, cache)):
        return hit
    cache.mkdir(parents=True, exist_ok=True)
    url = None
    if ct_file is None:
        ct_file, url = download(release, cache)
    rows, stated = read_source(ct_file)
    verified_by = verify_release(release, ct_file, stated, url)
    terms, missing = subset(rows, codelists)
    csv_path = cache / f"sdtm-ct-{release}.csv"
    _write_csv(csv_path, terms)
    manifest = {
        "release": release,
        "source": url or str(ct_file.resolve()),
        "source_sha256": sha256_file(ct_file),
        "verified_by": verified_by,
        "retrieved": date.today().isoformat(),
        "sha256": sha256_file(csv_path),
        "codelists": sorted(codelists - set(missing)),
        "missing_codelists": missing,
        "terms": len(terms),
    }
    (cache / f"sdtm-ct-{release}.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return CTSubset(release, csv_path, manifest)
