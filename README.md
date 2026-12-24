# TS Domain Skill

**Turn a clinical study protocol PDF into a draft SDTM Trial Summary (TS) domain.**

An agent skill for statistical programmers. Point your AI agent at a protocol and get
`ts.xlsx`: one row per TS parameter, every code attached from CDISC CT, every value
traced to a protocol page and quote, and the rows that need a human flagged first.

[![How the skill works: the agent reads the protocol and writes params.json; a script attaches codes, checks the rows and writes ts.xlsx; the programmer reviews the flagged rows.](docs/ts-workflow.svg)](docs/ts-workflow.svg)

## Install

Copy the `skill/ts-domain` folder to your agent's skills folder:

```sh
git clone https://github.com/brendazhang51/trial_design_workflow.git
cd trial_design_workflow

# Claude Code
mkdir -p ~/.claude/skills && cp -R skill/ts-domain ~/.claude/skills/

# Codex CLI
mkdir -p ~/.agents/skills && cp -R skill/ts-domain ~/.agents/skills/
```

You also need [uv](https://docs.astral.sh/uv/) (or Python 3.11+ with
`scripts/requirements.txt`). To update, replace the installed folder with the new one.

## Use

Ask your agent in plain words:

> Use the ts-domain skill on protocols/my-study.pdf

It asks **one short round of questions**. Skip any to take its default:

1. Your CDISC SDTM CT file (default: the bundled 2026-09-25 release)
2. Your SNOMED CT list for indication and diagnosis (default: those rows are flagged)
3. SDTMIG and SDTM versions (default: 3.4 and 2.0)
4. Data cutoff and sponsor D-U-N-S number (default: flagged)

Your answers are saved, so a second run of the same study asks nothing.

## What you get

`ts.xlsx` with two sheets:

- **TS**: the submission columns (TSPARMCD, TSVAL, TSVALCD, TSVCDREF, TSVCDVER, …).
- **Notes**: where each value came from (protocol page and quote, derivation rule or
  default), with **flagged rows first** and the reason for each.

The agent also lists the flags in its reply. Ask for `ts.xpt` too if you need it.

## What to know

- **Parameters:** FDA Study Data Technical Conformance Guide v6.3, Appendix B. All
  required parameters, plus the conditional ones your design calls for.
- **Codes come from files, never guesses.** CDISC CT from the release you give or the
  bundled one; country codes from a pinned ISO 3166-1 list; UNII, SNOMED CT, MED-RT
  and D-U-N-S only from lists or answers you give. Anything that can't be coded is
  flagged.
- **Quotes are checked.** The build stops if a quoted sentence is not in the protocol
  on its cited page.
- **Your protocol stays local.** The only network call is to ClinicalTrials.gov for the
  public NCT number, to fill registry ID, countries, enrollment and dates. Registry
  differences from the protocol are noted, never used to override it.
- **Scope:** TS only, SDTMIG v3.4 / SDTM 2.0, FDA profile. Tested in Claude Code on
  macOS; other agents are untested. No accuracy figure is claimed yet.

See [known limitations](docs/known-limitations.md) for details.

## More

- [Skill instructions](skill/ts-domain/SKILL.md) and [build and QC rules](skill/ts-domain/reference/build.md)
- [How codes are chosen, with SDTMIG and sdTCG citations](skill/ts-domain/reference/dictionaries.md)
- [Developer notes, test runs and milestones](docs/development.md)
