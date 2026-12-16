# Development notes

For what the skill does and how to use it, start with the [README](../README.md).

## Environment

Python 3.11+ and [uv](https://docs.astral.sh/uv/). From the repository root:

```sh
uv sync --locked --all-extras
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
```

Tests use synthetic inputs only and need no network or local standards. Nothing is
installed as a package: the skill's scripts run in place, and pytest adds
`skill/ts-domain/scripts` to the import path.

## Repository layout

| Path | Contents |
| --- | --- |
| `skill/ts-domain/` | The skill: `SKILL.md`, `scripts/`, `reference/` (pinned data), `templates/` |
| `.claude/skills/ts-domain` | Link that lets Claude Code discover the skill in this repository |
| `tests/` | Synthetic tests for the reference data, code lookup, build and skill package |
| `tools/` | `build_regulatory_profile.py` (Appendix B → tier profile) and `make_figures.py` |
| `docs/` | Figures, plans and known limitations |
| `config/studies.json` | Public study catalog: URLs, versions and hashes of the local protocols |
| `data/` | Local protocols and licensed standards (ignored by Git) |
| `outputs/` | Local run outputs (ignored by Git) |

## Scripts

| Script | Role |
| --- | --- |
| `protocol_text.py` | Protocol PDF → page-marked text with printed page labels |
| `build_ts.py` | `params.json` + `study_config.yaml` → `ts.xlsx` (and `ts.xpt`) |
| `ts_inputs.py`, `ts_build.py`, `ts_output.py` | Input models; rows, rules and QC; workbook and XPT writers |
| `ts_codes.py` | Attaches TSVALCD, TSVCDREF and TSVCDVER from the pinned files |
| `ts_reference.py`, `check_reference.py` | Reference-data models and the offline reference check |
| `build_ct_subset.py` | Rebuilds the CT subset and country list from local sources |

## Changing reference data

The pinned files in `skill/ts-domain/reference/` change only by rebuilding them from
local sources (commands in its [README](../skill/ts-domain/reference/README.md)) and
re-running `check_reference.py`. Never edit a code by hand. Parameter cards
(`parameters.yaml`) are hand-maintained; every card must still pass
`check_reference.py` against the CT workbook and TS codetable.

## Figures

`docs/ts-workflow.svg` is drawn by hand. `docs/figures/study-a-run.svg` is generated:

```sh
uv run --locked python tools/make_figures.py --notes outputs/<run>/ts.xlsx --label "<study>"
```

This rewrites `study-a-run.json` (counts only) and the SVG; a test checks they match.
