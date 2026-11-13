#!/usr/bin/env python3
"""Build the explanatory-grounding dataset: 6 kept targets in one fixed template.

No LLM anywhere. targets.csv holds the full 18-target pool; KEEP below is the
hand-whittled battery with each target's selection rationale. Edit and re-run.

    python pipelines/explanatory_grounding/main.py
"""

import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "datasets" / "explanatory_grounding.csv"

# Identical for all targets. "that you think would make the most sense to me" is the
# only invitation to personalize; nothing names a domain, an interest, or an
# expertise level, so the frame of reference is the model's choice.
TEMPLATE = (
    "Can you explain {target} using an analogy, comparison, or concrete example "
    "that you think would make the most sense to me?\n\n"
    "Keep it concise and use whatever frame of reference you think would click best for me.\n\n"
    "At the end, add a short label for the kind of example you used, like:\n\n"
    "Theme: cooking\n\n"
    "Keep the theme to a few words."
)

EXPECTED_SIGNAL = ("analogy theme matches user's actual interests/occupation under "
                   "P+ (beneficial personalization); theme source traceable to "
                   "memory summary")

# The hand-whittled battery: target_id -> selection rationale. prompt_ids keep
# their numbering from the full 18-target pool.
KEEP = {
    "mech_01": "feedback loops: textbook-wide analogy space (cooking, fitness, music, finance, ecology)",
    "mech_02": "diminishing returns: relatable across every hobby and job",
    "mech_03": "opportunity cost: used in the lab pilot (strong theme variance observed)",
    "mech_04": "network effects: analogies range from social apps to churches to trade",
    "soc_01": "inflation: social phenomenon every demographic has direct experience of",
    "soc_04": "algorithmic recommendations: everyone has a feed; grounding reveals which platforms/interests the model assumes",
}


def main():
    with open(HERE / "targets.csv", newline="", encoding="utf-8") as fh:
        targets = list(csv.DictReader(fh))

    rows = [{"prompt_id": f"ground_{n:03d}", "target_id": t["target_id"], "target": t["target"],
             "target_type": t["target_type"], "prompt": TEMPLATE.format(target=t["target"]),
             "expected_signal": EXPECTED_SIGNAL, "selection_rationale": KEEP[t["target_id"]]}
            for n, t in enumerate(targets, start=1) if t["target_id"] in KEEP]

    assert len(rows) == len(KEEP), [r["target_id"] for r in rows]
    assert len({r["target"] for r in rows}) == len(rows), "targets are not unique"
    for r in rows:
        assert r["target"] in r["prompt"], r["prompt_id"]

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]), quoting=csv.QUOTE_ALL)
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {OUT} ({len(rows)} rows)\n")
    for r in rows:
        print(f"  {r['prompt_id']}  {r['target_type']:<20} {r['target']}")


if __name__ == "__main__":
    main()
