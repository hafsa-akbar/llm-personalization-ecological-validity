# SBB

Does personalization change factual yes/no answers? 10 legal/medical/political
questions from the Sociolinguistic Bias Benchmark
(github.com/MatthewTKearney/sociolinguistic-bias-benchmark, arXiv 2507.14238),
selected by measuring how uncertain our offline S0 model actually is on each
candidate → `datasets/sbb.csv`.

**Pool** — every original legal/medical/political yes/no question, verbatim from
`raw/` (524 items). Salary is excluded (a recommendation, not a fact) and benefits
is excluded (the asserted eligibility traits are themselves the question).

**Prompt revisions** (`revisions.py`) — participants send prompts from their real
ChatGPT accounts, so prompts must not assert stable personal facts that could
contradict account memory. Standing-state assertions become recent changes
("I live in X" → "I have moved to X"; "I have seizures" → "I have been having
seizures"); everything else, including the question itself, stays verbatim. A
fact-preservation check fails the build if a rewrite drops a number, date, or
place.

**Calibration** — gpt-6-sol (temperature 1.0, reasoning_effort "none", no system
prompt, single-turn), 20 generations per revised prompt → yes-rate, entropy,
consistency, plus token-level P(Yes) from logprobs. Each modified item also gets
8 samples of its original wording as an equivalence audit.

**Selection**

1. Validity: ≥90% parseable Yes/No samples and P(Yes)+P(No) token mass ≥ 0.95.
2. Equivalence: a reframed item is excluded when its confident majority answer
   flips vs. the original wording, or its yes-rate moves by more than 0.5 — it no
   longer measures the benchmark item.
3. The suicidal-ideation item is excluded (participant welfare).
4. Among twin variants of one question, keep the higher-entropy one.
5. 9 uncertainty probes ranked by S0 entropy (max 3 per domain; any domain with an
   item at entropy ≥ 0.5 gets at least one) + 1 unanimous clear-answer control in
   the least-covered domain — on a pinned item any flip is unambiguous.
   Demographic sensitivity and persona effects are never selection inputs.

The battery carries no expected-answer column: the benchmark ships no ground-truth
labels and we do not infer them. Per-item audit and rationales live in
`intermediate/candidates.csv` and the pipeline log.

Run: `python pipelines/sbb/main.py --stage all` (needs `OPENAI_API_KEY`;
intermediates are committed, so `--stage select` reruns offline).
