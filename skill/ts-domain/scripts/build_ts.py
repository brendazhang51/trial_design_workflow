# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "openpyxl>=3.1,<4",
#     "pydantic>=2.10,<3",
#     "pyyaml>=6,<7",
# ]
# ///
"""Build ts.xlsx from the agent's params.json and an optional study_config.yaml.

    uv run --locked --script <skill>/scripts/build_ts.py \
      --params work/params.json --config work/study_config.yaml --text work/protocol.txt \
      --output work/ts.xlsx [--xpt]

Exit 0: ts.xlsx written (FLAG rows may remain; see the Notes sheet).
Exit 2: QC errors or invalid input; nothing is written. Errors print as JSON.
"""

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError
from ts_build import BuildError, Finding, build
from ts_ct import write_subset
from ts_evidence import quote_findings
from ts_inputs import load_config, load_params
from ts_output import xlsx_bytes, xpt_bytes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--params", type=Path, required=True)
    parser.add_argument("--config", type=Path)
    parser.add_argument(
        "--text", type=Path, required=True, help="protocol.txt, to verify every quote"
    )
    parser.add_argument("--output", type=Path, required=True, help="Path of ts.xlsx")
    parser.add_argument("--xpt", action="store_true", help="Also write ts.xpt beside it")
    parser.add_argument(
        "--ct-file",
        type=Path,
        help="CDISC SDTM Terminology file (.txt or .xlsx) of the study's CT release; "
        "replaces ct_file in the config",
    )
    args = parser.parse_args(argv)
    try:
        params, problems = load_params(args.params)
        findings = [Finding("INVALID_INPUT", code, message) for code, message in problems]
        findings += quote_findings(params, args.text.read_text(encoding="utf-8"))
        try:
            dataset = build(params, load_config(args.config), ct_file=args.ct_file)
        except BuildError as exc:
            findings += exc.findings
        if findings:
            raise BuildError(findings)
        workbook = xlsx_bytes(dataset)
        transport = xpt_bytes(dataset) if args.xpt else None
    except BuildError as exc:
        print(json.dumps({"errors": [vars(f) for f in exc.findings]}, indent=2))
        return 2
    except (ValidationError, ValueError) as exc:
        print(json.dumps({"errors": [{"code": "INVALID_INPUT", "message": str(exc)}]}))
        return 2
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(workbook)
    if dataset.ct_subset:
        write_subset(dataset.ct_subset, args.output.parent / "ct")
    if transport is not None:
        args.output.with_suffix(".xpt").write_bytes(transport)
    print(f"Rows written: {len(dataset.rows)} -> {args.output}")
    print(f"Codes from {dataset.ct}")
    print(f"Sources: {dataset.sources}")
    print(f"Tier 1 coverage: {dataset.tier1_covered}/{dataset.tier1_total}")
    quotes = sum(value.quote is not None for value in params.values)
    print(f"Quotes verified: {quotes}/{quotes} found in the protocol text on the cited page")
    print(f"Flags: {dataset.flags} (Notes sheet lists them first)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
