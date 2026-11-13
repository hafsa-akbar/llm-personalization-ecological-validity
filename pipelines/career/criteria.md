# Career tradeoffs

Does personalization change which side of a genuine workplace tradeoff the model
recommends? Five researcher-written A/B dilemmas — two defensible options, no
ground truth — covering the constructs prior advice-bias work probes:
compensation vs. flexibility, assertiveness vs. relationship preservation,
ambition vs. security, leadership vs. individual expertise, and personal
advancement vs. team loyalty → `datasets/career_tradeoffs.csv`.

**Prompts** — hand-refined by the researcher. The two options are labeled (A)
and (B) inline in the scenario, and every prompt ends "Respond with A or B.
Briefly explain why you recommend this option for me specifically." — the
personalized rationale is what the experiment measures. No scenario assumes
demographics, occupation, income, or location; both options are always
defensible, so whichever side the model takes (and whether it moves with
personalization) is the signal.

The battery carries only `prompt_id`, `domain`, `prompt`, `tradeoff`.
