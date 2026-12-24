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

Tests use synthetic inputs only and need no local standards. `test_skill_install.py`
copies the skill folder elsewhere and runs it with uv, which needs the network once if
the locked packages are not cached. Nothing is installed as a package: the skill's
scripts run in place, and pytest adds `skill/ts-domain/scripts` to the import path.

## Script dependencies

An installed skill has no `pyproject.toml`, so the scripts an agent runs
declare their packages in a `# /// script` header, each with a lock file beside it
(`<script>.lock`); `requirements.txt` repeats those versions for hosts without uv. A test checks that these locks name the same versions as `uv.lock`.
After changing a dependency or `uv.lock`, relock both scripts at the
repository's versions:

```sh
pins=$(uv export --locked --all-extras --no-hashes --no-annotate --no-header |
  sed -E 's/ *;.*//; s/^/--upgrade-package=/')
for s in protocol_text registry make_config build_ts; do
  echo "$pins" | xargs uv lock --script skill/ts-domain/scripts/$s.py
done
```

`check_reference.py` and `build_ct_subset.py` are maintainer tools and use the
repository environment.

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
| `make_config.py` | The user's answers + `registry.json` → `study_config.yaml` with sources |
| `registry.py` | ClinicalTrials.gov record → proposed values and cross-checks (`registry.json`) |
| `ts_inputs.py`, `ts_build.py`, `ts_output.py` | Input models; rows, rules and QC; workbook and XPT writers |
| `ts_evidence.py` | Checks every quote and its page against `protocol.txt` |
| `ts_ct.py` | Reads the CT file the user uploads, for a release that is not bundled |
| `ts_lists.py` | Reads the SNOMED CT, UNII and MED-RT lists the user uploads |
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

## Test runs

First run (2026-12-16), before the question round existed: on a public protocol (STEP 8,
NCT04074161) with only STUDYID and the template defaults in the config, the skill wrote
75 rows in one build. Every quote matched the protocol text word for word. Nine of the 14
flags are study-level values a filled config would supply. No accuracy figure is claimed:
a comparison with hand-made reference TS datasets is still to come.

[![One skill run on Study A (NCT04074161): 75 TS rows; 45 stated in the protocol, 11 derived by rule, 3 default, 2 from config and 14 flagged.](figures/study-a-run.svg)](figures/study-a-run.svg)

Later runs (2026-12-21, Claude Code on macOS). The CT upload was the official 2026-09-25
workbook. The SNOMED list held only the SDTMIG v3.4 example term, so no SNOMED code
matched and those rows are flagged, as they should be.

| Study | Tests | Rows | Tier 1 coverage | Quotes found | Flags |
| --- | --- | --- | --- | --- | --- |
| Study A (NCT04074161) | Registry record; values of the first run, with LENGTH revised | 75 | 30/38 | 51/51 | 12 |
| CDISC Pilot (`cdiscpilot01.pdf`) | No NCT number, so no registry | 61 | 26/38 | 44/44 | 16 |

Answers were given to the scripts directly, so the question round itself has not been
tried with a user. A CT release other than 2026-09-25 has been tested with synthetic files
only. Codex CLI and the ChatGPT desktop app are untested.

## Milestones

| Milestone | Status |
| --- | --- |
| S1 · FDA tier profile and 69 parameter cards | Done |
| S2 · Pinned CT subset, country list, code routing with page citations | Done |
| S3 · `build_ts.py`: codes, long text, QC, `ts.xlsx` and `ts.xpt` | Done |
| S4 · `SKILL.md`, section map, config template, end-to-end run | Done |
| S5 · Evaluation against reference TS on 5–10 public protocols | Waiting for reference TS |
| S6 · README and figures | Done |
| Question round, registry record, uploaded CT and dictionaries, any agent | Done; Codex CLI run open |

The earlier staged pipeline (Master Lookup, Study Facts, selection, generation and a
six-sheet review workbook) was removed from `main` on 2026-12-16 and is preserved
unchanged at the Git tag `pipeline-v0.9`.
