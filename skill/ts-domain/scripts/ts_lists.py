"""Code lists the user uploads: SNOMED CT, UNII and MED-RT terms with their codes.

A list is a .csv or .xlsx file with a term column, a code column and, for SNOMED,
optionally a version column. A term is found by its exact text ignoring case and
spacing, never by similarity. Nothing is looked up online.
"""

import csv
import io
import re
from dataclasses import dataclass
from pathlib import Path

from ts_codes import EXTERNAL_REF, normalise

LIST_FILES = {"SNOMED": "snomed_file", "UNII": "unii_file", "MED-RT": "medrt_file"}
COLUMNS = {  # header text, lower case and without punctuation
    "term": {"term", "description", "name", "preferred term", "fully specified name", "fsn"},
    "code": {"code", "concept id", "conceptid", "sctid", "snomed code", "unii", "nui"},
    "version": {"version", "release", "snomed version"},
}
SAFE_INTEGER = 10**15  # Excel keeps 15 digits; a longer ID typed as a number is damaged


class CodeListError(ValueError):
    """The uploaded list cannot be used; the message says what to correct."""


@dataclass(frozen=True)
class Entry:
    term: str
    code: str
    version: str | None


@dataclass(frozen=True)
class CodeList:
    dictionary: str
    filename: str
    entries: dict[str, tuple[Entry, ...]]

    def find(self, term: str) -> tuple[Entry | None, str | None]:
        """The one entry for a term, or why there is none."""
        found = self.entries.get(normalise(term), ())
        codes = sorted({entry.code for entry in found})
        if not found:
            return None, f"{term!r} is not in {self.filename}"
        if len(codes) > 1:
            return None, f"{term!r} has several codes in {self.filename}: {', '.join(codes)}"
        versions = {entry.version for entry in found}
        if len(versions) > 1:
            return None, f"{term!r} has several versions in {self.filename}"
        return found[0], None


def cell_text(cell, where: str) -> str:
    if cell is None:
        return ""
    if isinstance(cell, int | float) and not isinstance(cell, bool):
        if cell != int(cell):
            return str(cell)
        if abs(cell) >= SAFE_INTEGER:
            raise CodeListError(f"{where}: {cell} is a number with too many digits for Excel; "
                                "store the code column as text")  # fmt: skip
        return str(int(cell))
    return " ".join(str(cell).split())


def read_table(path: Path) -> list[list[str]]:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as exc:
            raise CodeListError(f"{path.name} is not UTF-8; save it as 'CSV UTF-8'") from exc
        rows = csv.reader(io.StringIO(text, newline=""))
    elif suffix == ".xlsx":
        from zipfile import BadZipFile

        from openpyxl import load_workbook

        try:
            rows = load_workbook(path, read_only=True, data_only=True).worksheets[0].values
        except (BadZipFile, KeyError, OSError) as exc:
            raise CodeListError(f"{path.name} is not a readable .xlsx workbook") from exc
    else:
        raise CodeListError(f"{path.name} is not a .csv or .xlsx file")
    return [
        [cell_text(cell, f"{path.name} row {number}") for cell in row]
        for number, row in enumerate(rows, start=1)
    ]


def find_columns(header: list[str], name: str) -> dict[str, int]:
    titles = [" ".join(re.sub(r"[^a-z0-9]+", " ", cell.casefold()).split()) for cell in header]
    found = {}
    for column, accepted in COLUMNS.items():
        hits = [i for i, title in enumerate(titles) if title in accepted]
        if len(hits) > 1:
            names = ", ".join(header[i] for i in hits)
            raise CodeListError(f"{name} has several {column} columns ({names}); keep one")
        if hits:
            found[column] = hits[0]
    if missing := [c for c in ("term", "code") if c not in found]:
        raise CodeListError(
            f"{name} has no {' or '.join(missing)} column. Name the columns "
            "'term', 'concept ID' (or 'code') and 'version'."
        )
    return found


def read_list(path: Path, dictionary: str, version: str | None = None) -> CodeList:
    """`version` is the user's answer, used where the file has no version."""
    header, *rows = read_table(path) or [[]]
    columns = find_columns(header, path.name)
    pattern = EXTERNAL_REF[dictionary][1]
    entries: dict[str, list[Entry]] = {}
    for number, row in enumerate(rows, start=2):
        cells = {name: row[i] if i < len(row) else "" for name, i in columns.items()}
        if not cells["term"] and not cells["code"]:
            continue
        if not cells["term"] or not re.fullmatch(pattern, cells["code"]):
            raise CodeListError(
                f"{path.name} row {number}: {cells['code']!r} for {cells['term']!r} is not a "
                f"valid {dictionary} code"
            )
        entry = Entry(cells["term"], cells["code"], cells.get("version") or version)
        entries.setdefault(normalise(entry.term), []).append(entry)
    if not entries:
        raise CodeListError(f"{path.name} has no terms")
    return CodeList(dictionary, path.name, {k: tuple(v) for k, v in entries.items()})
