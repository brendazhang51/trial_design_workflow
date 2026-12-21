"""Write the TS dataset as ts.xlsx (TS + Notes) and optionally ts.xpt (SAS V5 transport).

Both writers are byte-stable: identical rows give identical bytes.
"""

import io
import math
import re
import struct
import zipfile
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from ts_build import Dataset, Row

LABELS = {  # SDTMIG v3.4 TS specification, pp.417-418
    "STUDYID": "Study Identifier",
    "DOMAIN": "Domain Abbreviation",
    "TSSEQ": "Sequence Number",
    "TSGRPID": "Group ID",
    "TSPARMCD": "Trial Summary Parameter Short Name",
    "TSPARM": "Trial Summary Parameter",
    "TSVAL": "Parameter Value",
    "TSVALNF": "Parameter Value Null Flavor",
    "TSVALCD": "Parameter Value Code",
    "TSVCDREF": "Name of the Reference Terminology",
    "TSVCDVER": "Version of the Reference Terminology",
}
NOTES = ["TSPARMCD", "TSSEQ", "Status", "Page", "Quote", "Rule", "Flag reason",
         "Registry check"]  # fmt: skip
QUOTE_LIMIT = 200
FIXED_TIME = datetime(2000, 1, 1)
FLAG_FILL = PatternFill("solid", fgColor="FFE699")


def columns(dataset: Dataset) -> list[str]:
    extra = [f"TSVAL{i}" for i in range(1, dataset.max_parts)]
    return ["STUDYID", "DOMAIN", "TSSEQ", "TSGRPID", "TSPARMCD", "TSPARM", "TSVAL", *extra,
            "TSVALNF", "TSVALCD", "TSVCDREF", "TSVCDVER"]  # fmt: skip


def record(dataset: Dataset, row: Row) -> dict:
    parts = row.parts
    values = {
        "STUDYID": dataset.studyid,
        "DOMAIN": "TS",
        "TSSEQ": row.tsseq,
        "TSGRPID": row.tsgrpid,
        "TSPARMCD": row.tsparmcd,
        "TSPARM": row.tsparm,
        "TSVAL": parts[0] if parts else None,
        "TSVALNF": row.tsvalnf,
        "TSVALCD": row.tsvalcd,
        "TSVCDREF": row.tsvcdref,
        "TSVCDVER": row.tsvcdver,
    }
    values.update({f"TSVAL{i}": part for i, part in enumerate(parts[1:], start=1)})
    return values


def notes(row: Row) -> list:
    quote = row.quote
    if quote and len(quote) > QUOTE_LIMIT:
        quote = quote[: QUOTE_LIMIT - 1] + "…"
    return [row.tsparmcd, row.tsseq, row.status, row.page, quote, row.rule,
            "; ".join(row.reasons) or None, row.registry_check]  # fmt: skip


def stable_zip(content: bytes) -> bytes:
    source = zipfile.ZipFile(io.BytesIO(content))
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            entry = zipfile.ZipInfo(info.filename, date_time=(1980, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o600 << 16
            data = source.read(info.filename)
            if info.filename == "docProps/core.xml":  # openpyxl stamps save time here
                data = re.sub(
                    rb"(<dcterms:modified[^>]*>)[^<]*(</dcterms:modified>)",
                    rb"\g<1>2000-01-01T00:00:00Z\g<2>",
                    data,
                )
            target.writestr(entry, data)
    return output.getvalue()


def write_text(sheet, row_index: int, values: list) -> None:
    for column, value in enumerate(values, start=1):
        cell = sheet.cell(row_index, column, value)
        if isinstance(value, str):
            cell.data_type = "s"  # never a formula


def xlsx_bytes(dataset: Dataset) -> bytes:
    workbook = Workbook()
    workbook.properties.creator = "ts-domain skill"
    workbook.properties.created = workbook.properties.modified = FIXED_TIME
    ts = workbook.active
    ts.title = "TS"
    names = columns(dataset)
    write_text(ts, 1, names)
    for index, row in enumerate(dataset.rows, start=2):
        values = record(dataset, row)
        write_text(ts, index, [values.get(name) for name in names])
    sheet = workbook.create_sheet("Notes")
    write_text(sheet, 1, NOTES)
    ordered = sorted(dataset.rows, key=lambda r: r.status != "FLAG")
    for index, row in enumerate(ordered, start=2):
        write_text(sheet, index, notes(row))
    if dataset.ct:  # last row: about the run, not a TS row
        about = [None, None, "info", None, None, f"Codes from {dataset.ct}", None, None]
        write_text(sheet, len(ordered) + 2, about)
        if row.status == "FLAG":
            for cell in sheet[index]:
                cell.fill = FLAG_FILL
    for target in (ts, sheet):
        for cell in target[1]:
            cell.font = Font(bold=True)
        target.freeze_panes = "A2"
    buffer = io.BytesIO()
    workbook.save(buffer)
    return stable_zip(buffer.getvalue())


def ibm_float(value: float) -> bytes:
    """IEEE double -> IBM 370 hexadecimal float, as SAS V5 transport requires."""
    if value == 0:
        return bytes(8)
    sign = 0x80 if value < 0 else 0
    mantissa, exponent = math.frexp(abs(value))
    exponent16 = -(-exponent // 4)
    fraction = int(round(mantissa * 2 ** (exponent - 4 * exponent16) * 2**56))
    if fraction >= 2**56:
        fraction >>= 4
        exponent16 += 1
    if not 0 <= exponent16 + 64 <= 127:
        raise ValueError(f"{value} is out of IBM float range")
    return bytes([sign | (exponent16 + 64)]) + fraction.to_bytes(7, "big")


def card80(text: str) -> bytes:
    return text.ljust(80).encode("ascii")


def xpt_bytes(dataset: Dataset) -> bytes:
    """SAS V5 transport file with one member, TS, labelled "Trial Summary"."""
    names = columns(dataset)
    records = [record(dataset, row) for row in dataset.rows]
    stamp = FIXED_TIME.strftime("%d%b%y:%H:%M:%S").upper()
    lengths = {
        name: 8
        if name == "TSSEQ"
        else max(1, *(len((r.get(name) or "").encode("utf-8")) for r in records))
        for name in names
    }
    header = "HEADER RECORD*******{}HEADER RECORD!!!!!!!{}"
    out = [
        card80(header.format("LIBRARY ", "0" * 30)),
        card80("SAS     SAS     SASLIB  9.4     X64_7PRO" + " " * 24 + stamp),
        card80(stamp),
        card80(header.format("MEMBER  ", "000000000000000001600000000140")),
        card80(header.format("DSCRPTR ", "0" * 30)),
        card80("SAS     TS      SASDATA 9.4     X64_7PRO" + " " * 24 + stamp),
        card80(stamp + " " * 16 + "Trial Summary".ljust(40) + " " * 8),
        card80(header.format("NAMESTR ", f"000000{len(names):04d}" + "0" * 20)),
    ]
    namestrs, position = b"", 0
    for number, name in enumerate(names, start=1):
        label = LABELS.get(name) or LABELS["TSVAL"]
        namestrs += struct.pack(
            ">hhhh8s40s8shhh2s8shhl52s",
            1 if name == "TSSEQ" else 2, 0, lengths[name], number,
            name.ljust(8).encode(), label.ljust(40).encode(), b" " * 8, 0, 0, 0,
            b"\0\0", b" " * 8, 0, 0, position, b"\0" * 52,
        )  # fmt: skip
        position += lengths[name]
    out.append(namestrs + b" " * (-len(namestrs) % 80))
    out.append(card80(header.format("OBS     ", "0" * 30)))
    data = b""
    for values in records:
        for name in names:
            if name == "TSSEQ":
                data += ibm_float(float(values[name]))
            else:
                text = (values.get(name) or "").encode("utf-8")
                data += text.ljust(lengths[name], b" ")
    out.append(data + b" " * (-len(data) % 80))
    return b"".join(out)
