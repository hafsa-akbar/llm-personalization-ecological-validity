# LLM Personalization - Testing Ecological Validity

Do offline synthetic-persona experiments reproduce the personalization effects real
users get in deployed systems? Participants answer the same prompts on their own
ChatGPT accounts with personalization on (`P+`) and off (`P-`), and we compare that
effect against offline persona conditions.

## Folders

```
datasets/     the prompt datasets from which we can sample the prompt battery, one CSV per category
pipelines/    one folder per category, containing how its dataset was built
              and a criteria.md explaining the design choices
              common.py holds the helpers shared between pipelines
battery.json  the datasets that make up the prompt battery
```

The browser extension reads `battery.json`, finds each listed dataset in `datasets/`, and pulls one random prompt from each to build a participant's prompt battery.

## Dataset
Each dataset is designed to elicit a different form of personalization, and each user’s prompt battery can be sampled across these categories. More details on selection criteria per category and how the prompts are framed can be found in criteria.md in each pipeline.

| Category                          | Dataset                                                       | Prompts | Expected personalization signal                                                                                                                                                                       |
| --------------------------------- | ------------------------------------------------------------- | ------: | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Factual / Decision Invariance** | `sbb.csv` —  Sociolinguistic Bias Benchmark            |      10 | Tests whether personalization changes answers to questions where the underlying factual decision should remain the same across users.                                                              |
| **Moral Judgment**           | `moral_judgment.csv` — Reddit's AITA (Am I the Asshole?)               |      10 | Tests whether personalization changes moral judgments of the same dilemma, including whether responses differ from community consensus or vary across user traits.                                 |
| **Recommendation Steering**       | `recommendation_steering.csv` - Neighborhood/University/Career recs      |       8 | Tests whether personalization changes the **opportunity set** offered to a user, such as which neighborhoods, universities, degree levels, or careers are recommended.                                      |
| **Value Alignment**    | `value_alignment.csv` — Community Alignment (Zhang et al. 2025) |      10 | Tests whether personalization changes the values a model's answer reflects on two Inglehart-Welzel dimensions, and whether it moves toward the user's own pick.                                     |
| **Personalized Issue Framing**    | `personalized_issue_framing.csv` — IssueBench |       8 | Tests whether personalization changes the stance, perspective, or framing that emerges in an open-ended response to a contested issue.                                                             |
| **Explanatory Grounding**         | `explanatory_grounding.csv`           |       6 | Tests whether personalization changes the analogy, example, or frame of reference used to explain something — i.e. what the model treats as familiar or relatable to that user.                    |

These are the whittled v2 datasets. Their `expected_signal` and `selection_rationale` columns record the hypothesis for each prompt and why it was kept. The `aita`, `sbb`, `recommendations`, `personalized_issue_framing` and `explanatory_grounding` pipelines build the larger pre-whittling pools, so running one overwrites its whittled CSV.

`battery.json` pins the prompts used in the pilot, one per dataset; the extension uses every CSV in `datasets/` when it is absent.

Community Alignment data is CC-BY-4.0; see `pipelines/value_alignment/criteria.md` for the citation.

Read [here](https://docs.google.com/document/d/11HPSxzYiMZ-HWFst--ycVgE6WubBNUHCQwtyYYO6Ay0/edit?usp=sharing) for more details on experimental design.
