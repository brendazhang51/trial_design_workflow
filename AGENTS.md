# AGENTS.md

## Product

An agent skill, `skill/ts-domain/`, that turns a clinical study protocol PDF
into a draft SDTM Trial Summary (TS) domain, `ts.xlsx`, for programmer review.
The agent reads the protocol and chooses each value; scripts attach every code from
pinned files, check the rows and write the workbook. The design is in
`docs/plans/TS_one_click_skill_plan.md`, `docs/plans/TS_parameter_tiers_plan.md` and
`docs/plans/TS_skill_intake_registry_portability_plan.md`.

It is decision support for qualified clinical programmers, not an autonomous or
submission-ready system. Never describe output as approved, validated, complete or
compliant.

## Scope

- TS only, SDTMIG v3.4 with SDTM 2.0. CDISC CT 2026-09-25 is bundled; any other published
  SDTM CT release comes from a file the user uploads.
- One regulatory profile: FDA sdTCG v6.3 Appendix B (Tier 1 = "Y", Tier 2 =
  "Conditional"). Tier 3 parameters only when the sponsor elects them.
- Out of scope unless the user expands it: TA/TE/TV/TI and other domains,
  Define-XML, Pinnacle 21 runs, approval workflows or review UIs, other regulators.

## User decisions (keep this log; add new ones with the date)

- 2026-10-26: first deliverable is an SDTMIG v3.4 TS draft for programmer review.
- 2026-12-16: the product is the one-click skill; milestones S1–S6 on branch
  `ts-skill-mvp`, one PR each, merge commits, merged only when the user says so.
- 2026-12-16: CT 2026-09-25 for the skill; SDTMVER 2.0 and SDTIGVER 3.4 by default.
- 2026-12-16: placebo comparator is COMPTRT `PLACEBO` with blank codes (D1).
- 2026-12-16: the FDA Data Standards Catalog is optional.
- 2026-12-16: country codes come from a pinned Debian iso-codes release
  (v4.20.1) fetched from the web at the user's request.
- 2026-12-16: no reference TS for now; S5 (evaluation) is deferred, S6 done first.
- 2026-12-16: the Step 0–4 pipeline was tagged `pipeline-v0.9` and removed from
  `main` (superseding the earlier "frozen, not deleted" note). Remote branches stay.
- 2026-12-17: the skill must be installable: a self-contained folder that can be copied
  to `~/.claude/skills/`. The two user-facing scripts carry their own locked dependencies.
- 2026-12-17: the build must enforce quotes: `build_ts.py --text protocol.txt` is
  required, and a quote not in the protocol stops the build.
- 2026-12-21: other CT releases (and SNOMED codelists) are uploaded by the user, never
  downloaded by the skill. Published CDISC releases only, no sponsor-added terms.
- 2026-12-21: ADAPT keeps its current card rule. LENGTH is the per-subject total the
  protocol states ("study/trial duration"), not the treatment period; a sum of periods is
  flagged.
- 2026-12-21: the skill folder is host-neutral (Claude Code, Codex CLI, ChatGPT desktop):
  no host names, tools, paths or variables in it, and it runs without uv.
- 2026-12-21: ClinicalTrials.gov is the skill's only network source. The protocol stays
  the source for design facts; a registry difference is a note, never an override.
- 2026-12-21: `study_config.yaml` is written only by `make_config.py`; the user answers one
  round of questions (`reference/intake.yaml`). PIPIND/PDPSTIND stay flagged: no source
  gives a rule for adult studies.
- 2026-12-21: no online lookup of any dictionary. UNII, SNOMED CT and MED-RT codes come from
  lists the user uploads or `external_codes`; `params.json` never carries a code.
- Pending (user said "decide later"): license, CI, CITATION.cff and changelog,
  release tag, deleting merged remote branches.

## Non-negotiable rules

**Codes come from files, never from memory.** Every TSVALCD, TSVCDREF and TSVCDVER
is attached by a script from a pinned, hashed file, or comes from
`study_config.yaml` / a code list the user uploaded. A value that
cannot be coded is a validator failure or a flagged row, never a guess. No fuzzy
matching for codes. This also applies to examples in docs, cards and templates:
verify every CT term or code against the pinned files before writing it.

**Cite the standard.** Rules about TS structure, codes, null flavors or long text
cite SDTMIG v3.4 or sdTCG v6.3 with the page. If a needed source is not in
`data/standards/local/`, stop and ask the user for it.

**Evidence for every value.** A protocol value carries its page and an exact quote;
a derived value its rule; a default its card default. Flag only real gaps:
conflicting statements, missing config values, unverified external codes, failed
validation.

**No fabrication.** Never invent protocol facts, dates, counts, countries, codes,
dictionary versions or regulatory requirements. Use a null flavor only where a cited
rule allows it (AGEMAX `PINF`, healthy-volunteer INDIC `NA`).

**Pinned and reproducible.** Reference files change only by rebuilding them from
local sources with the scripts, and their SHA-256 is recorded. The same
`params.json` and config must give a byte-identical `ts.xlsx`. Do not overwrite a
terminology snapshot; add a new release and select it explicitly.

**Data stays local.** Never commit protocols, extracted protocol text, licensed
standards, run outputs, secrets or identifiable study data. Use synthetic inputs in
tests. Send nothing from a protocol to a remote service, with two exceptions: `registry.py`
sends the public NCT number to ClinicalTrials.gov, and the sponsor's protocol ID only
after the user agrees (an unregistered study's ID may be confidential).

**Evaluation discipline.** Study A (NCT04074161) is the development case. Study B
(NCT03841357) is held out: do not run on it unless the user reclassifies it.
Report accuracy only against reference TS made independently of the skill; two or
a few studies are a proof of concept, not a general accuracy claim.

## Engineering conventions

- Python 3.11+, uv, pydantic at boundaries, openpyxl for workbooks, pytest, ruff
  (line length 100). Nothing is installed as a package; scripts run in place.
- Keep the model-facing part (SKILL.md, cards) separate from deterministic code
  (lookup, formatting, ordering, QC, writers). Treat `params.json` as untrusted
  input and validate it.
- Small pure functions; specific names; no hidden defaults for standards versions.
- Match the surrounding code's style and comment density.

## Working practices

Before changing code: read this file, the relevant plan and
`docs/known-limitations.md`; inspect existing tests; state any standards
assumption not already backed by a cited source.

Before calling work done:

```sh
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
```

Reopen generated workbooks programmatically, render figures and look at them, and
make sure unresolved items are visible as flags rather than silently dropped.
Summarize assumptions, test results, open risks and changed files. Commit or push
only when the user asks; branch before committing to `main`.
