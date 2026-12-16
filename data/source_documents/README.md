# Local protocols

Put protocol PDFs here to run the skill on them. PDFs and extracted text are
ignored by Git and are never committed. Only use documents you are allowed to
process; a public registry copy is not automatically free to redistribute.

`config/studies.json` records the two public studies used so far, with their
ClinicalTrials.gov URLs, versions, file names, page counts and SHA-256 hashes, so
the same local inputs can be reproduced.

| Study | Key | Registry ID | Role |
| --- | --- | --- | --- |
| STEP 8 | `study_a` | NCT04074161 | Development case; first end-to-end skill run (2026-12-16) |
| LIMIT-JIA | `study_b` | NCT03841357 | Held-out evaluation case; do not run on it unless reclassified |

Evaluation rules:

1. Check the catalog hash before a run.
2. Freeze the skill, cards and rules before running a held-out study. If its
   results drive changes, label later runs as post-evaluation regressions.
3. Report accuracy only against a reference TS made independently of the skill.

Write run outputs to a new folder under `outputs/` (also ignored).
