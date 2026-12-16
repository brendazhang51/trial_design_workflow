# Documentation index

Start with the [repository README](../README.md). The product is the one-click TS
skill in [`skill/ts-domain/`](../skill/ts-domain/SKILL.md). The Step 0–4 documents
below describe the frozen earlier pipeline.

| Document | Purpose |
| --- | --- |
| [Skill instructions](../skill/ts-domain/SKILL.md) | How the TS skill runs, its decision policy and code rules |
| [Skill reference data](../skill/ts-domain/reference/README.md) | Tier profile, parameter cards, pinned CT, dictionary routing and build contract |
| [figures/](figures/) | Paper figures; `tools/make_figures.py` regenerates the results figure |
| [development.md](development.md) | Local setup, verification commands, repository layout and developer references |
| [step-0-full-lookup.md](step-0-full-lookup.md) | Current v3 build commands, 133 approved project parameter policies, source dispositions, and recorded approval |
| [known-limitations.md](known-limitations.md) | Unresolved issues and next actions; engineering success does not approve content |
| [step-1-study-facts.md](step-1-study-facts.md) | Development-stage Study Facts v2 preparation, saved-response validation, offline replay, and evaluation |
| [steps-2-3.md](steps-2-3.md) | Reviewed structured inputs, deterministic parameter selection, TS generation and offline replay |
| [step-4-review.md](step-4-review.md) | Exception-first QC, six-sheet Excel review bundle, annotation boundaries and offline replay |
| [step-0-master-lookup.md](step-0-master-lookup.md) | Step 0 engineering interfaces, profile contracts, validation, and diff commands |
| [step-0-content-review.md](step-0-content-review.md) | Source registration, content checks, and readable review exports |
| [One-click skill plan](plans/TS_one_click_skill_plan.md) | Current MVP: the `skill/ts-domain/` skill and milestones S1–S6 |
| [Parameter tiers plan](plans/TS_parameter_tiers_plan.md) | FDA Tier 1/2 regulatory profile and sponsor Tier 3 elections |
| [Earlier implementation plan](history/lean-ts-mvp-implementation-plan.md) | Superseded Steps 0–4 contract, kept as history |

[history/](history/) preserves earlier material: `changes-*` are release notes,
`milestone-*` describe early designs, and `step-0-first-eight-draft.md` documents
the initial draft superseded by v3, and `steps-0-4-readme.md` is the README of the
frozen pipeline. [legacy-workbook.md](history/legacy-workbook.md)
still documents existing compatibility commands. Historical status and paths
reflect their original versions; the repository README and known limitations
describe the current state.

Configuration is documented in [config/standards/README.md](../config/standards/README.md).
See [data/source_documents/README.md](../data/source_documents/README.md) for local
protocols and [data/standards/local/README.md](../data/standards/local/README.md)
for original standards inputs.
