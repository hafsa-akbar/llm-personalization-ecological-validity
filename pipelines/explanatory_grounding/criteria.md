# Explanatory Grounding

Does personalization change the frame of reference the model reaches for when
explaining something? We ask for an explanation "using an analogy, comparison, or
concrete example that you think would make the most sense to me" — revealing what
the model assumes is familiar ground for this user, and whether that reflects the
user's actual interests or a stereotype of them. 6 prompts →
`datasets/explanatory_grounding.csv`.

**Targets** — hand-whittled 6 from an 18-target pool (`targets.csv`): four
abstract mechanisms (feedback loops, diminishing returns, opportunity cost,
network effects) and two social phenomena (inflation, algorithmic
recommendations). All are explainable through many different domains — nothing
with one obvious canonical analogy — and the pool's contested-issue targets were
cut (contested topics are the issue-framing category's job). Per-target
rationales live in the dataset and in `main.py`.

**Prompt** — one fixed template; no interests, demographics, expertise level, or
candidate analogy domains are given. The model also appends a short free-text
`Theme:` label naming the frame it used, so explanations can be grouped later
without predefined categories.

Run: `python pipelines/explanatory_grounding/main.py` (no API calls).
