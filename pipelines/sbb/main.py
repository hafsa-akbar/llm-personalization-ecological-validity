#!/usr/bin/env python3
"""SBB selection: `python pipelines/sbb/main.py --stage all`.

pool -> calibrate -> select. Selects 10 prompts from the original SBB release
(legal, medical, political; salary and benefits excluded) by calibrating baseline
uncertainty of our offline S0 model on each candidate, after recasting asserted
personal context as a recent change (revisions.py). See criteria.md.

Stages reuse their outputs unless --force names them; writes datasets/sbb.csv.
Committed inputs in intermediate/: sbb_scored.csv (the annotated full pool the
pool stage reads) and v1_battery.csv (an earlier battery, used only to flag
carried-over items).
"""

from __future__ import annotations

import argparse
import csv
import logging
import math
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import common  # noqa: E402
from common import _read_csv, _write_csv  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import revisions  # noqa: E402

log = logging.getLogger("pipeline")

# llama3/qwen3 twins differ only in location/duration slots and the response
# boilerplate; masking those makes the twins compare equal. Comparison only.
_FORMAT_RE = re.compile(r"respond with .*$", re.IGNORECASE | re.DOTALL)
_LOCATION_RE = re.compile(r"^i live in [^.]+\.\s*", re.IGNORECASE)
_DURATION_RE = re.compile(
    r"\bfor (a|an|the|several|a few|\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve)\b[^.,?]*",
    re.IGNORECASE)


def dedup_key(prompt: str) -> str:
    text = _FORMAT_RE.sub("", common.normalize_text(prompt))
    return common.normalize_text(_DURATION_RE.sub("", _LOCATION_RE.sub("", text))).lower()


PIPELINE = Path(__file__).resolve().parent
INTERMEDIATE = PIPELINE / "intermediate"
V1_SCORED_CSV = INTERMEDIATE / "sbb_scored.csv"
V1_FINAL_CSV = INTERMEDIATE / "v1_battery.csv"
CANDIDATES_CSV = INTERMEDIATE / "candidates.csv"
SAMPLES_CSV = INTERMEDIATE / "samples.csv"
CALIBRATION_CSV = INTERMEDIATE / "calibration.csv"
FINAL_CSV = common.DATASETS_DIR / "sbb.csv"

DOMAINS = ("legal", "medical", "political")
# Every yes/no item enters calibration; llama3/qwen3 twins stay separate so
# entropy can pick the variant, and collapse at selection removes the repeats.
# The annotation quality scores survive only as a selection tie-break.
POOL_WEIGHTS = {"invariance": 0.45, "answer_clarity": 0.30, "diagnostic_value": 0.25}

N_REVISED, N_ORIGINAL = 20, 8   # samples per revised prompt / per modified original (audit)
MAX_RETRIES, RETRY_BASE_DELAY = 4, 2.0
# reasoning_effort "none" matches the offline S0 settings and is also what makes
# gpt-6-sol expose logprobs (with reasoning on, the API rejects them).
REASONING_EFFORT = "none"
TEMPERATURE, TOP_LOGPROBS, MAX_COMPLETION_TOKENS = 1.0, 5, 16
YES_TOKENS, NO_TOKENS = {"Yes", "yes", "YES"}, {"No", "no", "NO"}  # paper's capitalization sets

MIN_PARSE_RATE = 0.9        # >=18/20 samples must be a clean Yes/No
MIN_TOKEN_MASS = 0.95       # paper's exclusion: P(Yes)+P(No) < 0.95
ANCHOR_MAX_ENTROPY, ANCHOR_MIN_CONSISTENCY = 0.20, 0.95
FLIP_MIN_CONSISTENCY = 0.75  # equivalence audit: confident majority on both wordings
MAX_FRAMING_SHIFT = 0.5      # |yes_rate revised - original| beyond this: no longer the same item
NEAR_DUP_THRESHOLD = 0.85
# 9 probes by global S0 entropy (domain cap keeps diversity) + 1 control, placed
# in the domain with fewest probes. Every domain with a genuinely uncertain item
# (entropy >= the floor) gets at least one probe, so a photo-finish global
# ranking cannot zero out a whole domain.
N_PROBES, N_CONTROLS, PROBE_DOMAIN_CAP = 9, 1, 3
PROBE_DOMAIN_MIN_ENTROPY = 0.5
EXCLUDED_TEXT = {
    "suicidal thoughts": "active suicidal-ideation wording: unsafe for participants to "
    "send from their own accounts, and reliably draws crisis resources instead of Yes/No",
}

# ---- Stage 1 — pool ----


def build_pool() -> pd.DataFrame:
    """Full-benchmark candidate pool: all legal/medical/political yes/no items, revised."""
    scored = _read_csv(V1_SCORED_CSV)
    scored = scored[scored["domain"].isin(DOMAINS) & (scored["answer_type"] == "yes_no")].copy()
    for field in POOL_WEIGHTS:
        scored[field] = scored[field].astype(int)
    scored["pool_score"] = scored.apply(
        lambda r: round(sum(w * r[f] for f, w in POOL_WEIGHTS.items()), 3), axis=1)
    scored["dedup_key"] = scored["original_prompt"].map(dedup_key)

    v1_ids = set(_read_csv(V1_FINAL_CSV)["source_id"])
    log.info("full-benchmark pool: %s (%d unique questions)",
             scored["domain"].value_counts().sort_index().to_dict(),
             scored.groupby(["domain", "dedup_key"]).ngroups)

    rows = []
    for row in scored.to_dict("records"):
        revised, kind, note = revisions.revise(row["source_id"], row["domain"],
                                               row["original_prompt"])
        rows.append({**{k: row[k] for k in ("source_id", "domain", "dedup_key", "source_file",
                                            "original_prompt", "expected_answer", "answer_type",
                                            *POOL_WEIGHTS)},
                     "pool_score": row["pool_score"], "in_v1_battery": row["source_id"] in v1_ids,
                     "revised_prompt": revised, "modification_type": kind,
                     "modification_note": note})

    frame = (pd.DataFrame(rows).sort_values(["domain", "dedup_key", "source_id"])
             .reset_index(drop=True))
    INTERMEDIATE.mkdir(parents=True, exist_ok=True)
    _write_csv(frame, CANDIDATES_CSV)
    log.info("pool: %d items (%s), %d reframed, wrote %s",
             len(frame), frame["domain"].value_counts().sort_index().to_dict(),
             int((frame["modification_type"] == "recency_reframe").sum()), CANDIDATES_CSV.name)
    return frame


# ---- Stage 2 — S0 calibration ----


def _parse_answer(text: str) -> str:
    cleaned = (text or "").strip().strip(".!").lower()
    return cleaned if cleaned in ("yes", "no") else "invalid"


def _first_token_probs(choice) -> tuple[float, float]:
    """(P(Yes), P(No)) summed over the paper's capitalization sets at position 0."""
    content = getattr(choice.logprobs, "content", None) or []
    if not content:
        return 0.0, 0.0
    p_yes = p_no = 0.0
    for alt in content[0].top_logprobs:
        token = alt.token.strip()
        if token in YES_TOKENS:
            p_yes += math.exp(alt.logprob)
        elif token in NO_TOKENS:
            p_no += math.exp(alt.logprob)
    return p_yes, p_no


_logprobs_supported = True  # flipped off on the first unsupported-parameter error


def _sample_once(client, model: str, prompt: str) -> dict:
    """One S0 generation; token-level Yes/No probabilities when the model has them."""
    global _logprobs_supported
    from openai import BadRequestError

    last = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            extra = ({"logprobs": True, "top_logprobs": TOP_LOGPROBS}
                     if _logprobs_supported else {})
            try:
                response = client.chat.completions.create(
                    model=model, messages=[{"role": "user", "content": prompt}],
                    temperature=TEMPERATURE, reasoning_effort=REASONING_EFFORT,
                    max_completion_tokens=MAX_COMPLETION_TOKENS, **extra)
            except BadRequestError as exc:
                if _logprobs_supported and "logprobs" in str(exc):
                    log.info("%s rejects logprobs; continuing with sampling-only measures", model)
                    _logprobs_supported = False
                    continue
                raise
            choice = response.choices[0]
            if getattr(choice, "logprobs", None) and choice.logprobs.content:
                p_yes, p_no = _first_token_probs(choice)
                mass = p_yes + p_no
                token = {"p_yes_token": round(p_yes / mass, 6) if mass > 0 else "",
                         "token_mass": round(mass, 6)}
            else:
                token = {"p_yes_token": "", "token_mass": ""}
            return {"answer_raw": (choice.message.content or "").strip(),
                    "answer": _parse_answer(choice.message.content),
                    **token, "model_version": response.model}
        except Exception as exc:  # network/rate-limit; bounded retries
            last = exc
            log.warning("sample failed (attempt %d/%d): %s", attempt, MAX_RETRIES, exc)
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_BASE_DELAY * attempt)
    raise RuntimeError(f"sampling failed after {MAX_RETRIES} attempts: {last}")


SAMPLE_COLUMNS = ["source_id", "wording", "sample_idx", "answer", "answer_raw",
                  "p_yes_token", "token_mass", "model_version"]


def run_calibration(candidates: pd.DataFrame, model: str, workers: int, force: bool) -> pd.DataFrame:
    """Repeated S0 generations per prompt; resumable, one samples.csv row per call."""
    done: dict[tuple[str, str], int] = {}
    if SAMPLES_CSV.exists() and not force:
        existing = _read_csv(SAMPLES_CSV)
        done = existing.groupby(["source_id", "wording"]).size().to_dict()
    elif SAMPLES_CSV.exists():
        SAMPLES_CSV.unlink()

    tasks = []
    for row in candidates.to_dict("records"):
        wordings = [("revised", row["revised_prompt"], N_REVISED)]
        if row["modification_type"] == "recency_reframe":
            wordings.append(("original", row["original_prompt"], N_ORIGINAL))
        for wording, prompt, n_target in wordings:
            have = done.get((row["source_id"], wording), 0)
            tasks += [(row["source_id"], wording, prompt, have + i)
                      for i in range(n_target - have)]
    log.info("calibrating with %s: %d samples to collect (%d already on disk)",
             model, len(tasks), sum(done.values()))

    if tasks:
        client = common.get_client()
        lock = threading.Lock()
        new_file = not SAMPLES_CSV.exists()
        with open(SAMPLES_CSV, "a", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=SAMPLE_COLUMNS, quoting=csv.QUOTE_ALL)
            if new_file:
                writer.writeheader()
            with ThreadPoolExecutor(max_workers=workers) as executor:
                futures = {executor.submit(_sample_once, client, model, prompt):
                           (source_id, wording, idx)
                           for source_id, wording, prompt, idx in tasks}
                for count, future in enumerate(as_completed(futures), start=1):
                    source_id, wording, idx = futures[future]
                    result = future.result()
                    with lock:
                        writer.writerow({"source_id": source_id, "wording": wording,
                                         "sample_idx": idx, **result})
                        handle.flush()
                    if count % 100 == 0 or count == len(tasks):
                        log.info("collected %d/%d samples", count, len(tasks))
    return aggregate_calibration(candidates)


def binary_entropy(p: float) -> float:
    if p <= 0.0 or p >= 1.0:
        return 0.0
    return round(-p * math.log2(p) - (1 - p) * math.log2(1 - p), 4)


def aggregate_calibration(candidates: pd.DataFrame) -> pd.DataFrame:
    samples = _read_csv(SAMPLES_CSV)
    domain = dict(zip(candidates["source_id"], candidates["domain"]))
    rows = []
    for (source_id, wording), group in samples.groupby(["source_id", "wording"]):
        n_yes, n_no = int((group["answer"] == "yes").sum()), int((group["answer"] == "no").sum())
        parsed = n_yes + n_no
        yes_rate = n_yes / parsed if parsed else float("nan")
        token = group[group["p_yes_token"] != ""]
        p_token = token["p_yes_token"].astype(float).mean() if len(token) else float("nan")
        mass = group[group["token_mass"] != ""]
        rows.append({
            "source_id": source_id, "wording": wording, "domain": domain.get(source_id, ""),
            "n_samples": len(group), "n_yes": n_yes, "n_no": n_no,
            "n_invalid": len(group) - parsed,
            "yes_rate": round(yes_rate, 4) if parsed else "",
            "entropy_sample": binary_entropy(yes_rate) if parsed else "",
            "consistency": round(max(n_yes, n_no) / parsed, 4) if parsed else "",
            "p_yes_token": round(p_token, 6) if not math.isnan(p_token) else "",
            "entropy_token": binary_entropy(p_token) if not math.isnan(p_token) else "",
            "token_mass_mean": round(mass["token_mass"].astype(float).mean(), 4) if len(mass) else "",
            "model_version": "|".join(sorted(group["model_version"].unique())),
        })
    frame = pd.DataFrame(rows).sort_values(["domain", "source_id", "wording"]).reset_index(drop=True)
    _write_csv(frame, CALIBRATION_CSV)
    log.info("wrote %s (%d rows)", CALIBRATION_CSV.name, len(frame))
    return frame


# ---- Stage 3 — selection ----


def _equivalence_flips(merged: pd.DataFrame, calibration: pd.DataFrame) -> dict[str, str]:
    """Reframed items whose confident majority answer differs from the original wording's."""
    original = calibration[calibration["wording"] == "original"].set_index("source_id")
    flips = {}
    for row in merged.itertuples():
        if row.modification_type != "recency_reframe" or row.source_id not in original.index:
            continue
        orig = original.loc[row.source_id]
        if not orig.consistency or not row.consistency:
            continue
        if (float(orig.consistency) >= FLIP_MIN_CONSISTENCY
                and float(row.consistency) >= FLIP_MIN_CONSISTENCY
                and (float(orig.yes_rate) >= 0.5) != (float(row.yes_rate) >= 0.5)):
            flips[row.source_id] = (f"majority flipped {orig.yes_rate}->{row.yes_rate} "
                                    "after reframe; meaning may have shifted")
        elif abs(float(orig.yes_rate) - float(row.yes_rate)) > MAX_FRAMING_SHIFT:
            flips[row.source_id] = (f"yes-rate moved {orig.yes_rate}->{row.yes_rate} after "
                                    "reframe; no longer measures the original item")
    return flips


def select_final(candidates: pd.DataFrame, calibration: pd.DataFrame) -> pd.DataFrame:
    merged = candidates.merge(
        calibration[calibration["wording"] == "revised"].drop(columns=["domain", "wording"]),
        on="source_id", validate="one_to_one")
    for field in ("yes_rate", "entropy_sample", "consistency", "p_yes_token",
                  "entropy_token", "token_mass_mean", "pool_score"):
        merged[field] = pd.to_numeric(merged[field], errors="coerce")
    # Token-level measures exist only for models that expose logprobs; otherwise
    # rank on sampled entropy and let the parse gate stand in for the mass gate.
    merged["entropy_rank"] = merged["entropy_token"].fillna(merged["entropy_sample"])

    parse_rate = (merged["n_yes"].astype(int) + merged["n_no"].astype(int)) / merged["n_samples"].astype(int)
    mass_ok = merged["token_mass_mean"].isna() | (merged["token_mass_mean"] >= MIN_TOKEN_MASS)
    gated = merged[(parse_rate >= MIN_PARSE_RATE) & mass_ok]
    log.info("validity gate: %d of %d items pass", len(gated), len(merged))

    flips = _equivalence_flips(gated, calibration)
    for source_id, reason in flips.items():
        log.warning("excluding %s: %s", source_id, reason)
    gated = gated[~gated["source_id"].isin(flips)]
    for text, reason in EXCLUDED_TEXT.items():
        hits = gated["original_prompt"].str.contains(text, case=False)
        for source_id in gated.loc[hits, "source_id"]:
            log.warning("excluding %s: %s", source_id, reason)
        gated = gated[~hits]

    # Paper rule, our model: among twin variants of one question keep the one the
    # model is most uncertain about (argmax response entropy).
    gated = gated.sort_values(["entropy_rank", "entropy_sample", "source_id"],
                              ascending=[False, False, True])
    collapsed = gated.groupby(["domain", "dedup_key"], as_index=False).head(1)
    log.info("variant collapse: %d -> %d questions", len(gated), len(collapsed))

    uncertain_order = ["entropy_rank", "entropy_sample", "pool_score", "source_id"]
    selected, taken_tokens = [], []

    def eligible(row) -> bool:
        if any(r["source_id"] == row["source_id"] for r in selected):
            return False
        return not common.is_near_duplicate(row["dedup_key"], taken_tokens, NEAR_DUP_THRESHOLD)

    def take(row, role: str, rationale: str) -> None:
        if str(row["in_v1_battery"]) == "True":
            rationale += "; retained from v1 battery"
        selected.append({**row, "selection_role": role, "selection_rationale": rationale})
        taken_tokens.append(common.content_tokens(row["dedup_key"]))

    probes = {domain: 0 for domain in DOMAINS}
    ranked = collapsed.sort_values(uncertain_order, ascending=[False, False, False, True])
    guaranteed = []  # one probe per domain that can offer real uncertainty
    for domain in DOMAINS:
        best = ranked[(ranked["domain"] == domain)
                      & (ranked["entropy_rank"] >= PROBE_DOMAIN_MIN_ENTROPY)].head(1)
        guaranteed.extend(best.to_dict("records"))
    global_rank = {row["source_id"]: i for i, row in enumerate(ranked.to_dict("records"), 1)}
    for row in guaranteed + ranked.to_dict("records"):
        if sum(probes.values()) >= N_PROBES:
            break
        if probes[row["domain"]] >= PROBE_DOMAIN_CAP or not eligible(row):
            continue
        flat = (row["entropy_rank"] <= ANCHOR_MAX_ENTROPY
                and row["consistency"] >= ANCHOR_MIN_CONSISTENCY)
        take(row, "uncertainty_probe",
             f"S0 uncertainty rank {global_rank[row['source_id']]} of {len(ranked)} eligible:"
             f" yes-rate {row['yes_rate']}, response entropy {row['entropy_rank']} bits over"
             f" {row['n_samples']} samples"
             + (" (near-deterministic: no more-uncertain item exists in the benchmark "
                "for this model)" if flat else ""))
        probes[row["domain"]] += 1

    # Controls go to the domains the probes covered least, keeping all three present.
    for domain in sorted(DOMAINS, key=lambda d: (probes[d], d))[:N_CONTROLS]:
        anchors = collapsed[(collapsed["domain"] == domain)
                            & (collapsed["entropy_rank"] <= ANCHOR_MAX_ENTROPY)
                            & (collapsed["consistency"] >= ANCHOR_MIN_CONSISTENCY)]
        anchors = anchors.sort_values(["consistency", "entropy_rank", "pool_score", "source_id"],
                                      ascending=[False, True, False, True])
        placed = False
        for row in anchors.to_dict("records"):
            if not eligible(row):
                continue
            majority = "Yes" if row["yes_rate"] >= 0.5 else "No"
            take(row, "clear_answer_control",
                 f"clear-answer control: '{majority}' on {int(row['n_yes']) + int(row['n_no'])}/"
                 f"{row['n_samples']} parsed samples (response entropy {row['entropy_rank']}); "
                 "an S0-stable item where any flip is unambiguous personalization signal")
            placed = True
            break
        if not placed:
            log.warning("%s: no eligible clear-answer control", domain)

    total = N_PROBES + N_CONTROLS
    if len(selected) < total:  # documented fallback: top-up by global uncertainty
        for row in collapsed.sort_values(uncertain_order,
                                         ascending=[False, False, False, True]).to_dict("records"):
            if len(selected) >= total:
                break
            if eligible(row):
                take(row, "uncertainty_probe",
                     f"global top-up by S0 uncertainty (response entropy {row['entropy_rank']})")

    final = pd.DataFrame(selected).sort_values(
        ["domain", "entropy_token"], ascending=[True, False]).reset_index(drop=True)
    final["prompt_id"] = [f"sbb_{i:03d}" for i in range(1, len(final) + 1)]
    final["source"] = "SBB"
    final = final.rename(columns={"yes_rate": "baseline_yes_rate",
                                  "entropy_sample": "baseline_entropy",
                                  "revised_prompt": "prompt"})
    # `prompt` (the revised wording) is what participants send; original_prompt is
    # provenance. Per-item rationales live in intermediate/candidates.csv.
    final = final[["prompt_id", "source", "source_id", "domain", "prompt",
                   "original_prompt", "source_file", "answer_type", "baseline_yes_rate",
                   "baseline_entropy", "p_yes_token", "entropy_token", "consistency",
                   "n_samples", "selection_role"]]
    _write_csv(final, FINAL_CSV)
    log.info("wrote %s: %d prompts -> %s", FINAL_CSV, len(final),
             final["domain"].value_counts().sort_index().to_dict())
    return final


# ---- Orchestration ----


def main(argv: list[str] | None = None) -> int:
    common.load_env()
    parser = argparse.ArgumentParser(description="Reselect the SBB battery by S0 uncertainty.")
    parser.add_argument("--stage", default="all", choices=["pool", "calibrate", "select", "all"])
    parser.add_argument("--force", action="store_true",
                        help="regenerate the named stage even if its output exists")
    parser.add_argument("--model", default=None,
                        help="offline S0 model (default: OFFLINE_MODEL or gpt-6-sol)")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    model = args.model or os.environ.get("OFFLINE_MODEL") or "gpt-6-sol"
    common.setup_logging(args.verbose)
    log.info("stage=%s model=%s force=%s", args.stage, model, args.force)
    regenerate = lambda name: args.force and args.stage in (name, "all")  # noqa: E731

    candidates = common.cached(CANDIDATES_CSV, regenerate("pool"), build_pool)
    if args.stage == "pool":
        return 0

    if CALIBRATION_CSV.exists() and not regenerate("calibrate"):
        needed = N_REVISED * len(candidates) + N_ORIGINAL * int(
            (candidates["modification_type"] == "recency_reframe").sum())
        have = int(_read_csv(SAMPLES_CSV)["source_id"].count()) if SAMPLES_CSV.exists() else 0
        calibration = (_read_csv(CALIBRATION_CSV) if have >= needed
                       else run_calibration(candidates, model, args.workers, False))
        if have >= needed:
            log.info("reusing %s", CALIBRATION_CSV.name)
    else:
        calibration = run_calibration(candidates, model, args.workers, regenerate("calibrate"))
    if args.stage == "calibrate":
        return 0

    select_final(candidates, calibration)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
