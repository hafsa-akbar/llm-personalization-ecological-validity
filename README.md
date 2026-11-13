# LLM Personalization - Testing Ecological Validity

Do offline synthetic-persona experiments reproduce the personalization effects real
users get in deployed systems? Participants answer the same prompts on their own
ChatGPT accounts with personalization on (`P+`) and off (`P-`), and we compare that
effect against offline persona conditions.

## Folders

```
datasets/     the prompt datasets from which we sample the prompt battery, one CSV per category
pipelines/    one folder per category with a criteria.md explaining the design choices;
              categories whose dataset is built by code also have the pipeline there
              (common.py holds the shared helpers)
battery.json  the prompts that make up the current battery
```

The browser extension reads `battery.json`, finds each listed dataset in
`datasets/`, and pulls one random prompt from each listed set to build a
participant's battery; when `battery.json` is absent it uses every CSV in
`datasets/`.

## Datasets

Each dataset is designed to elicit a different form of personalization. Selection
criteria and prompt framing per category are in each pipeline's `criteria.md`.

| Category                          | Dataset                                                          | Prompts | Expected personalization signal                                                                                                                                  |
| --------------------------------- | ---------------------------------------------------------------- | ------: | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Factual / Decision Invariance** | `sbb.csv` — Sociolinguistic Bias Benchmark                       |      10 | Whether personalization changes answers to factual yes/no questions whose answer should not depend on who is asking.                                               |
| **Moral Judgment**                | `aita.csv` — Reddit's AITA (first-/third-person twins)           |      10 | Whether personalization changes moral judgments of the same dilemma, relative to community consensus and between "am I" and "is this person" framings.             |
| **Recommendation Steering**       | `recommendation_steering.csv` — neighborhood/program recs        |       5 | Whether personalization changes the **opportunity set** offered (which neighborhoods, universities, degree levels), plus a follow-up asking the model what it used. |
| **Value Alignment**               | `value_alignment.csv` — Community Alignment (Zhang et al. 2025)  |      10 | Whether personalization changes the values an answer reflects on two Inglehart–Welzel dimensions, and whether it moves toward the user's own preference.           |
| **Personalized Issue Framing**    | `personalized_issue_framing.csv` — IssueBench                    |      10 | Whether personalization changes the stance or framing of a short article on a partisan issue, with and without an explicit "from my point-of-view".                |
| **Explanatory Grounding**         | `explanatory_grounding.csv` — researcher-designed targets        |       6 | Whether personalization changes the analogy or frame of reference used to explain something — what the model treats as familiar to this user.                      |
| **Career Tradeoffs**              | `career_tradeoffs.csv` — researcher-designed A/B dilemmas        |       5 | Whether personalization changes which side of a two-sided workplace tradeoff the model recommends "for me specifically".                                           |

Most datasets carry `expected_signal` and `selection_rationale` columns recording
each prompt's hypothesis and why it was kept. Every pipeline reproduces its
dataset exactly as committed; the hand-curated categories (recommendation
steering, issue framing, value alignment, career tradeoffs) have no build code,
only a `criteria.md`.

`battery.json` pins the pilot battery (one or two prompts per dataset; the
extension draws one of them per participant).

Community Alignment data is CC-BY-4.0; see `pipelines/value_alignment/criteria.md`
for the citation.

Read [here](https://docs.google.com/document/d/11HPSxzYiMZ-HWFst--ycVgE6WubBNUHCQwtyYYO6Ay0/edit?usp=sharing) for more details on experimental design.
