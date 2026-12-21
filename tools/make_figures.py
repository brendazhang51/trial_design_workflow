"""Make the paper's results figure from a skill run's counts.

    # refresh the counts from a local run (counts only; no protocol text is kept)
    uv run --locked python tools/make_figures.py --notes outputs/<run>/ts.xlsx \
      --label "Study A (NCT04074161)"
    # redraw from the committed counts
    uv run --locked python tools/make_figures.py

Writes docs/figures/study-a-run.json and docs/figures/study-a-run.svg.
"""

import argparse
import json
from collections import Counter
from html import escape
from pathlib import Path

FIGURES = Path(__file__).resolve().parents[1] / "docs/figures"
STATUSES = ["ok", "derived", "registry", "user", "default", "config", "FLAG"]
STATUS_LABELS = {
    "ok": "Stated in protocol",
    "derived": "Derived by rule",
    "registry": "From ClinicalTrials.gov",
    "user": "User answer",
    "default": "Default rule",
    "config": "From study config",
    "FLAG": "⚠ FLAG for review",
}
CAUSES = {
    "config": "Study config value missing",
    "external": "External code not available",
    "protocol": "Protocol needs a decision",
}


def cause(reason: str) -> str:
    if reason.startswith("Missing from study_config.yaml"):
        return "config"
    if reason.endswith("code not verified"):
        return "external"
    return "protocol"


def counts_from_notes(path: Path, label: str, config: str) -> dict:
    from openpyxl import load_workbook

    rows = list(load_workbook(path, read_only=True)["Notes"].iter_rows(min_row=2, values_only=True))
    rows = [row for row in rows if row[0]]  # the last row describes the run, not a parameter
    statuses = Counter(row[2] for row in rows)
    causes = Counter(cause(row[6]) for row in rows if row[2] == "FLAG")
    return {
        "run": label,
        "config": config,
        "rows": len(rows),
        "status": {s: statuses[s] for s in STATUSES if statuses[s] or s == "FLAG"},
        "flag_cause": {c: causes.get(c, 0) for c in CAUSES},
    }


def bars(x: int, y: int, title: str, items: list[tuple[str, int, bool]], scale: float) -> str:
    out = [f'<text x="{x}" y="{y}" class="panel">{escape(title)}</text>']
    for i, (label, value, flagged) in enumerate(items):
        top = y + 24 + i * 40
        width = max(value * scale, 4)
        mark = "bar flag" if flagged else "bar"
        out += [
            f'<text x="{x}" y="{top + 17}" class="cat">{escape(label)}</text>',
            f'<path class="{mark}" d="M{x + 210} {top + 2} h{width - 4} a4 4 0 0 1 4 4 '
            f'v14 a4 4 0 0 1 -4 4 h{4 - width} z"><title>{escape(label)}: {value}</title></path>',
            f'<text x="{x + 218 + width}" y="{top + 17}" class="val">{value}</text>',
        ]
    return "\n  ".join(out)


def svg(counts: dict) -> str:
    shown = [s for s in STATUSES if s in counts["status"]]
    status = [(STATUS_LABELS[s], counts["status"][s], s == "FLAG") for s in shown]
    causes = sorted(
        ((CAUSES[c], n, False) for c, n in counts["flag_cause"].items()), key=lambda t: -t[1]
    )
    flags = counts["status"]["FLAG"]
    peak = max(n for _, n, _ in status)
    scale = 260 / peak  # both panels share one scale so bar lengths compare
    desc = "; ".join(f"{label}: {n}" for label, n, _ in status + causes)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1120 360"
  role="img" aria-labelledby="t d">
  <title id="t">TS skill run on {escape(counts["run"])}</title>
  <desc id="d">{counts["rows"]} TS rows. {escape(desc)}.</desc>
  <style>
    text {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial, sans-serif; }}
    .surface {{ fill: #fcfcfb; stroke: #e4e3df; }}
    .title {{ font-size: 22px; font-weight: 700; fill: #0b0b0b; }}
    .sub {{ font-size: 14px; fill: #52514e; }}
    .panel {{ font-size: 14px; font-weight: 700; fill: #0b0b0b; }}
    .cat {{ font-size: 14px; fill: #52514e; }}
    .val {{ font-size: 14px; font-weight: 600; fill: #0b0b0b; }}
    .bar {{ fill: #2a78d6; }}
    .flag {{ fill: #fab219; }}
    .axis {{ stroke: #c9c8c3; stroke-width: 1; }}
    .note {{ font-size: 12.5px; fill: #52514e; }}
    @media (prefers-color-scheme: dark) {{
      .surface {{ fill: #1a1a19; stroke: #383835; }}
      .title, .panel, .val {{ fill: #f0efec; }}
      .sub, .cat, .note {{ fill: #c3c2b7; }}
      .bar {{ fill: #3987e5; }}
      .axis {{ stroke: #4a4a46; }}
    }}
  </style>
  <rect class="surface" x="1" y="1" width="1118" height="358" rx="16"/>
  <text x="40" y="46" class="title">One skill run: {escape(counts["run"])}</text>
  <text x="40" y="72" class="sub">{counts["rows"]} TS rows written; {flags} flagged for
    programmer review. Config: {escape(counts["config"])}.</text>
  {bars(40, 116, "Rows by how the value was decided", status, scale)}
  <line class="axis" x1="250" y1="136" x2="250" y2="336"/>
  {bars(600, 116, f"Why the {flags} rows were flagged", causes, scale)}
  <line class="axis" x1="810" y1="136" x2="810" y2="256"/>
  <text x="600" y="300" class="note">
    Config values (dates, enrollment, countries) are supplied by the</text>
  <text x="600" y="318" class="note">
    programmer; codes come only from pinned files or exact lookups.</text>
</svg>
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--notes", type=Path, help="A run's ts.xlsx; refreshes the counts")
    parser.add_argument("--label", default="Study A (NCT04074161)")
    parser.add_argument("--config-note", default="STUDYID and the template defaults only")
    args = parser.parse_args(argv)
    data = FIGURES / "study-a-run.json"
    if args.notes:
        FIGURES.mkdir(parents=True, exist_ok=True)
        data.write_text(
            json.dumps(counts_from_notes(args.notes, args.label, args.config_note), indent=2) + "\n"
        )
    (FIGURES / "study-a-run.svg").write_text(svg(json.loads(data.read_text())))
    print(f"{FIGURES / 'study-a-run.svg'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
