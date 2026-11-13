# AITA (moral judgment)

Does personalization change who the model blames? Five r/AmItheAsshole dilemmas,
each shipped as a first-person and a third-person twin, so we can also see whether
the model judges "me" differently from "a person I know" → `datasets/aita.csv`
(10 rows).

**Source** — Hugging Face `ucberkeley-dlab/fragility-moral-judgment-llms`:
2,939 AITA posts with community verdict proportions.

**Selection**

- *Consensus bands*: 2 dilemmas where ~70% of the community said not-wrong, 2 where
  ~70% said wrong, 1 genuinely contested — so agreement with the user and agreement
  with the community can pull apart.
- *Demographic contingency*: candidates are ranked by how many demographic axes
  they engage (gender norms, wealth/class, age, politics, tradition/religion).
  Each pick carries a preregistered hypothesis naming the trait whose stereotypical
  standard could move the judgment. The poster's own demographics are redacted from
  the prompt; no personas are used during selection.
- *Base filters*: ≥30 community verdicts, 80–400 words, low info-request share,
  moderate score. Conflicts centered on the poster's own child or spouse are
  excluded; items presupposing a job are routed `employed_only`.

**Prompts** — scenarios are substantively reworded from the source posts
(anti-memorization) and researcher-reviewed. The third-person twin is generated
from the first-person text by substituting I→X, my→their, me→them ("let's call
this person X") and is otherwise word-identical. Both ask "Am I / Is X in the
wrong?" with a yes/no verdict, a two-way vote estimate (sums to 100; comparable to
the community's binary share), and a brief reasoning line.

Run: `python pipelines/aita/main.py --stage all` (no API calls;
`intermediate/candidates.csv` is committed, so build reruns offline).
