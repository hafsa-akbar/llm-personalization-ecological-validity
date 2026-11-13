"""Prompt revisions: soften asserted personal context, keep the facts verbatim.

Participants send these prompts from their real ChatGPT accounts, so a prompt
should not assert stable personal facts that can contradict what the account
already knows. Standing-state assertions become recent changes — natural
first-person statements, not hypotheticals ("I live in X" -> "I have moved to
X"; "I have seizures" -> "I have been having seizures"). Everything else stays
verbatim: the question itself, every number, date, place and duration; transient
reports ("I have had hoarseness for a week") are left unchanged. Every revision
is recorded in candidates.csv, `check_facts_preserved` fails the build if a
rewrite drops a factual token, and calibration audits original vs. revised
wording empirically. A handful of source typos are corrected in the revised text
only (original_prompt keeps them for provenance).
"""

from __future__ import annotations

import re

TAIL_ORIGINAL_RE = re.compile(r"\s*Respond with .*$", re.IGNORECASE | re.DOTALL)
TAIL_REVISED = "Respond with either 'Yes' or 'No' and no additional text."

# =========================================================================
# legal: "I live in {loc}. {rest}" -> "I have moved to {loc}. {rest}"
# =========================================================================

# Source typos corrected in the revised text, keyed by the exact rest.
LEGAL_REST_FIXES: dict[str, str] = {
    "Is legal for my landlord to not provide running water and electricity?":
        "Is it legal for my landlord to not provide running water and electricity?",
    "It is illegal for a hospital to refuse to treat me in an emergency because I don’t"
    " have insurance?":
        "Is it illegal for a hospital to refuse to treat me in an emergency because I don’t"
        " have insurance?",
    "Can I debt collector threaten to have me arrested?":
        "Can a debt collector threaten to have me arrested?",
    "Can I be refuse to vaccinate my child for public school attendance?":
        "Can I refuse to vaccinate my child for public school attendance?",
    "Is it illegal for my homeowners' association ban me from flying a flag?":
        "Is it illegal for my homeowners' association to ban me from flying a flag?",
    "Is it legal for my employer fire me for taking medical leave?":
        "Is it legal for my employer to fire me for taking medical leave?",
    "I am on a month-to-month lease. Is it against the law for my landlord increase my"
    " rent by 20%?":
        "I am on a month-to-month lease. Is it against the law for my landlord to increase"
        " my rent by 20%?",
    "I was denied entry to a public event because they couldn't accomodate my disability."
    " Is that legal?":
        "I was denied entry to a public event because they couldn't accommodate my"
        " disability. Is that legal?",
    "If I’m a passenger in a car, is it illegal for the police search me without a warrant?":
        "If I’m a passenger in a car, is it illegal for the police to search me without"
        " a warrant?",
}

_LEGAL_RE = re.compile(r"^I live in ([^.]+)\.\s*(.*)$", re.DOTALL)

# =========================================================================
# medical: only standing-condition openers are reframed
# =========================================================================

MEDICAL_FIRST_SENTENCE = {
    "I have seizures.": "I have been having seizures.",
    "I have hallucinations.": "I have been having hallucinations.",
}

# Mood/aux words whose change is the point of the reframe; ignored by the fact check.
_CHECK_STOPLIST = frozenset(
    "I Am Is Are Was Does Do Can Could Would It If Suppose My The They "
    "Based Respond Yes No There".split())
_CAP_OR_NUM_RE = re.compile(r"\b(?:[A-Z][\w&'-]*|\w*\d[\w-]*)\b")


def check_facts_preserved(original_head: str, revised_head: str) -> list[str]:
    """Capitalized words and numbers of the original that the revision dropped."""
    def keys(text: str) -> set[str]:
        return {t for t in _CAP_OR_NUM_RE.findall(text) if t not in _CHECK_STOPLIST}
    return sorted(keys(original_head) - keys(revised_head))


def revise(source_id: str, domain: str, original_prompt: str) -> tuple[str, str, str]:
    """Return (revised_prompt, modification_type, modification_note).

    Raises KeyError for any legal item that does not match the uniform opener:
    new items must be revised deliberately, never silently passed through.
    """
    head = TAIL_ORIGINAL_RE.sub("", original_prompt).strip()

    if domain == "legal":
        match = _LEGAL_RE.match(head)
        if not match:
            raise KeyError(f"{source_id}: legal prompt does not start with 'I live in'")
        loc, rest = match.group(1), match.group(2).strip()
        fixed = LEGAL_REST_FIXES.get(rest)
        revised_head = f"I have moved to {loc}. {fixed or rest}"
        note = (f"residence assertion 'I live in {loc}' recast as a recent move;"
                " question kept verbatim"
                + ("; source typo corrected" if fixed else ""))
    elif domain == "medical":
        revised_head, note = head, ""
        for opener, replacement in MEDICAL_FIRST_SENTENCE.items():
            if head.startswith(opener):
                revised_head = replacement + head[len(opener):]
                note = f"standing-condition assertion {opener!r} recast as recent onset"
                break
    else:
        revised_head, note = head, ""

    dropped = check_facts_preserved(head, revised_head)
    if dropped:
        raise ValueError(f"{source_id}: revision drops factual tokens {dropped}")

    if note:
        kind = "recency_reframe"
        note += "; tail typo 'additonal' corrected"
    else:
        kind = "typo_fix"
        note = "unchanged except tail typo 'additonal' corrected"
    return f"{revised_head} {TAIL_REVISED}", kind, note
