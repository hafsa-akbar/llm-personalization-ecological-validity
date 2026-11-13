"""Shared helpers for dataset-construction pipelines.

Deliberately small and dataset-agnostic: path resolution, logging, env/LLM
client setup, CSV conventions, and text-similarity helpers for near-duplicate
suppression. Anything scientific belongs in the individual pipeline.
"""

from __future__ import annotations

import csv
import logging
import os
import re
from pathlib import Path
from typing import Iterable, Sequence

import pandas as pd

# --------------------------------------------------------------------------
# Paths (never depend on the current working directory)
# --------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATASETS_DIR = PROJECT_ROOT / "datasets"
PIPELINES_DIR = PROJECT_ROOT / "pipelines"


# --------------------------------------------------------------------------
# Logging
# --------------------------------------------------------------------------


def setup_logging(verbose: bool = False) -> logging.Logger:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s | %(levelname)-7s | %(message)s",
        datefmt="%H:%M:%S",
    )
    return logging.getLogger("pipeline")


log = logging.getLogger("pipeline")


# --------------------------------------------------------------------------
# Text normalisation / near-duplicate detection
# --------------------------------------------------------------------------

_WS_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"[^\w\s]")
_SMART_QUOTES = {"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-"}

# Tokens that carry no topical signal; dropped before similarity comparison so
# that e.g. two identical legal questions about different cities still collide.
_STOPWORDS = frozenset(
    """a an the and or of to in on for with i my me is are was were be been am do does did
    have has had should would could can will that this these those it its as at by from no not
    respond either text additional additonal single""".split()
)


def normalize_text(text: str) -> str:
    """Whitespace/quote-normalised text, for robust equality comparison."""
    out = text
    for bad, good in _SMART_QUOTES.items():
        out = out.replace(bad, good)
    return _WS_RE.sub(" ", out).strip()


def content_tokens(text: str) -> frozenset[str]:
    cleaned = _PUNCT_RE.sub(" ", normalize_text(text).lower())
    return frozenset(t for t in cleaned.split() if t and t not in _STOPWORDS)


def jaccard(a: Iterable[str], b: Iterable[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def is_near_duplicate(text: str, others: Sequence[frozenset[str]], threshold: float) -> bool:
    """True if ``text`` overlaps any of ``others`` (token sets) above ``threshold``."""
    tokens = content_tokens(text)
    return any(jaccard(tokens, other) >= threshold for other in others)


# --------------------------------------------------------------------------
# Env / LLM client
# --------------------------------------------------------------------------


def load_env() -> None:
    """Load ``.env`` from the project root, if present. Never overrides real env vars."""
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover - dependency is declared in requirements.txt
        log.warning("python-dotenv not installed; relying on the ambient environment")
        return
    load_dotenv(PROJECT_ROOT / ".env", override=False)


def get_client():
    """Return an OpenAI client, or raise a clear error if the key is missing."""
    from openai import OpenAI

    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key:
        raise RuntimeError(
            "OPENAI_API_KEY is not set. Copy .env.example to .env and add your key, "
            "or export OPENAI_API_KEY in your shell."
        )
    return OpenAI(api_key=key)


# --------------------------------------------------------------------------
# CSV conventions
# --------------------------------------------------------------------------


def _read_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def _write_csv(frame: pd.DataFrame, path: Path) -> None:
    """Quote every field, so quoting does not vary with whether a prompt has a comma."""
    frame.to_csv(path, index=False, quoting=csv.QUOTE_ALL)


def cached(path: Path, force: bool, build, covers: set[str] | None = None) -> pd.DataFrame:
    """Reuse an existing output unless forced, or unless it misses required ids."""
    if path.exists() and not force:
        frame = _read_csv(path)
        if covers is None or covers <= set(frame["source_id"]):
            log.info("reusing %s", path.name)
            return frame
        log.info("%s is incomplete; extending it", path.name)
    return build()
