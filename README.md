# Trial Design Workflow

**From a study protocol to a complete SDTM Trial Summary (TS) domain in one run.**

Built for statistical programmers. A Claude Code skill reads the protocol and
chooses each TS value. Scripts attach every code from pinned files, check the
rows and write `ts.xlsx`. Rows that need a human are flagged and listed first.
The result is a draft for programmer review, not a submission-ready dataset.

[![The TS domain skill: Claude reads the local protocol PDF by section and writes params.json; build_ts.py attaches codes from pinned files, checks the rows and writes ts.xlsx with TS and Notes sheets; an optional study_config.yaml supplies study-level values; the programmer reviews the flagged rows.](docs/ts-workflow.svg)](docs/ts-workflow.svg)

## How it works

| Step | Who | What happens |
| --- | --- | --- |
| **1 · Read** | Claude | Reads the protocol by section (synopsis, design, eligibility, treatment, statistics), guided by one card per TS parameter. |
| **2 · Decide** | Claude | Writes `params.json`: one entry per value with its page and exact quote, the derivation rule, or the default rule. |
| **3 · Build** | Script | `build_ts.py` attaches TSVALCD, TSVCDREF and TSVCDVER from pinned files, checks ISO 8601 values, splits long text, assigns TSSEQ and runs QC. It stops if any quote is not in the protocol text on its cited page. An error sends Claude back to fix `params.json` once. |
| **4 · Review** | Programmer | Opens `ts.xlsx`: the **TS** sheet has the submission columns; the **Notes** sheet shows where each value came from, with flagged rows first. |

**Claude decides values. Scripts attach every code. Programmers review the flags.**

## Install

The skill is a plain [Agent Skills](https://agentskills.io) folder. Clone the repository,
then copy `skill/ts-domain` to where your agent looks for skills:

```sh
git clone https://github.com/brendazhang51/trial_design_workflow.git
cd trial_design_workflow
```

| Agent | Copy the folder to |
| --- | --- |
| Claude Code | `mkdir -p ~/.claude/skills && cp -R skill/ts-domain ~/.claude/skills/` |
| Codex CLI | `mkdir -p ~/.agents/skills && cp -R skill/ts-domain ~/.agents/skills/` |
| ChatGPT desktop app | Not confirmed: its documentation supports skills but does not name the folder. Try `~/.agents/skills/` |

Install [uv](https://docs.astral.sh/uv/) as well: on the first run it downloads the
scripts' Python packages at the versions locked beside each script. Without uv the agent
can use Python 3.11+ and `scripts/requirements.txt`. The clone is not needed afterwards.
To update, delete the installed `ts-domain` folder and copy the new version.

## Run it

In any folder, ask for it in plain words, for example
*"Use the ts-domain skill on protocols/my-study.pdf"*. Inside this repository it works
without installing, because [`skill/ts-domain/`](skill/ts-domain/SKILL.md) is linked
from `.claude/skills/`.
Give it an optional [`study_config.yaml`](skill/ts-domain/templates/study_config.yaml)
with what a protocol cannot tell: actual enrollment, study dates, countries, the
sponsor's D-U-N-S number and any verified external codes.

The build step can also be run directly on a saved `params.json`:

```sh
uv run --locked --script ~/.claude/skills/ts-domain/scripts/build_ts.py \
  --params work/params.json --config work/study_config.yaml \
  --text work/protocol.txt --output work/ts.xlsx --xpt
```

Rebuilding from the same `params.json` gives a byte-identical workbook. The input
format and every QC rule are in [build.md](skill/ts-domain/reference/build.md).

## Which parameters

| Tier | Rows | Source |
| --- | --- | --- |
| **1 · Must** | Always present; a missing value is a flagged row | FDA Study Data Technical Conformance Guide v6.3, Appendix B, "Y" (38 parameters) |
| **2 · Design-driven** | Present when the design calls for it (e.g. INTMODEL for interventional studies) | sdTCG v6.3 Appendix B, "Conditional" (25 parameters) |
| **3 · Optional** | Only when the sponsor elects it in `study_config.yaml` | Every other TSPARMCD in CDISC CT; cards exist for DOSE, DOSU, DOSFRQ, ROUTE, RANDOM, TINDTP |

The 63 Appendix B rows were read from the local PDF with their page numbers
([profile](skill/ts-domain/reference/fda-sdtcg-v6.3-clinical.json)).

## Where the codes come from

- **CDISC CT 2026-09-25**: a pinned subset with synonyms. The script matches the
  exact submission value, then an exact synonym, then the same text ignoring case
  and spacing. A value that is not in its parameter's own codelist stops the build.
- **ISO 3166-1** country codes from a pinned release of Debian `iso-codes`.
- **UNII, SNOMED CT, MED-RT, D-U-N-S**: only from `study_config.yaml` or an exact-name
  lookup with its source recorded. Otherwise the row is flagged.

How each TSVCDREF and TSVALCD rule follows SDTMIG v3.4 and sdTCG v6.3, with page
citations, is in [dictionaries.md](skill/ts-domain/reference/dictionaries.md).

## First run

[![One skill run on Study A (NCT04074161): 75 TS rows; 45 stated in the protocol, 11 derived by rule, 3 default, 2 from config and 14 flagged. Of the 14 flags, 9 are missing study config values, 3 are external codes not available and 2 need a protocol decision.](docs/figures/study-a-run.svg)](docs/figures/study-a-run.svg)

On a public protocol (STEP 8, NCT04074161) with only STUDYID and the template
defaults in the config, the skill wrote 75 rows in one build. Every quote matched
the protocol text word for word. Nine of the 14 flags are study-level values a filled config
would supply. **No accuracy figure is claimed:** a comparison with hand-made
reference TS datasets is still to come.

## Where the project stands

| Milestone | Status |
| --- | --- |
| S1 · FDA tier profile and 69 parameter cards | Done |
| S2 · Pinned CT subset, country list, code routing with page citations | Done |
| S3 · `build_ts.py`: codes, long text, QC, `ts.xlsx` and `ts.xpt` | Done |
| S4 · `SKILL.md`, section map, config template, end-to-end run | Done |
| S5 · Evaluation against reference TS on 5–10 public protocols | Waiting for reference TS |
| S6 · README and figures | This page |

Open items are tracked in [known limitations](docs/known-limitations.md).

## Scope

TS only, SDTMIG v3.4 with SDTM 2.0 and CDISC CT 2026-09-25, FDA as the only
regulatory profile. Not in scope: TA/TE/TV/TI and other domains, Define-XML,
Pinnacle 21 runs, approval workflows and other regulators' profiles. Protocols
and licensed standards stay local and are never committed.

The earlier staged pipeline (Master Lookup, Study Facts, selection, generation and
a six-sheet review workbook) was removed from `main` on 2026-12-16 and is preserved
unchanged at the Git tag `pipeline-v0.9`.

## Further reading

- [Skill instructions](skill/ts-domain/SKILL.md) and [reference data](skill/ts-domain/reference/README.md)
- [One-click skill plan](docs/plans/TS_one_click_skill_plan.md) and [parameter tiers plan](docs/plans/TS_parameter_tiers_plan.md)
- [Setup and developer notes](docs/development.md)
- [Known limitations](docs/known-limitations.md)
- [Documentation index](docs/README.md)
