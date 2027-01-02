"""Detect rule delegations in a bill's text: "The department shall adopt rules ...".

Pure functions, no database and no model. Florida bill text arrives with the
Legislature's markup flattened to `[added: ...]` and `[deleted: ...]`: text in
`[deleted: ...]` is being removed by the bill and is ignored; text in
`[added: ...]` is new law, so a delegation found there is marked `is_new`.

Only a real delegation matches: a named body that "shall"/"may"/"must" adopt,
promulgate or establish rules. Title lines ("revising rulemaking authority of
the Auditor General"), "Rulemaking Authority 120.54" citations and other
boilerplate contain no such verb phrase and are not matched.

Ticket 6j5J3CFfWhQ54qQG (bill vagueness plan, step 5); the bill page display and
the "left to agency rules" ambiguity reason are separate steps that read this.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_DELETED = re.compile(r"\[deleted:[^\]]*\]", re.IGNORECASE)
_MARKUP = re.compile(r"\[(?:added|deleted):\s*|\]")

# "<body> (shall|may|must) [by <date>,] adopt rules": body is the words before the verb in the same clause.
_DELEGATION = re.compile(
    r"(?P<body>(?:the|each|a|an)\s+[A-Za-z][A-Za-z ,'&-]{1,80}?)\s*"
    r"(?:,\s*)?(?P<modal>shall|may|must)\s+(?:(?:by|before)\s+[A-Z][^,]{3,40},\s*)?"
    r"(?:also\s+)?(?:adopt|promulgate|establish)\s+(?:by\s+)?(?:administrative\s+)?rules?\b",
    re.IGNORECASE,
)
# A bare "May adopt rules ..." / "shall adopt rules" (the subject sits in the line above, as in lists).
_BARE = re.compile(r"(?:^|[\s\]:;])(?P<modal>shall|may|must)\s+(?:(?:by|before)\s+[A-Z][^,]{3,40},\s*)?adopt\s+rules?\b", re.IGNORECASE)


@dataclass(frozen=True)
class RuleDelegation:
    agency: str | None  # "department", "Agency for Health Care Administration"; None if the subject is not in the sentence
    modal: str  # "shall" | "may" | "must"
    is_new: bool  # the delegation sits in text this bill adds
    quote: str  # the surrounding sentence, markup removed


def _clean(text: str) -> str:
    return " ".join(_MARKUP.sub(" ", text).split())


_ASIDE = re.compile(r",\s*(?:in (?:consultation|coordination|conjunction)|after|acting|with)\b.*$", re.IGNORECASE)


def _agency(body: str) -> str | None:
    body = _ASIDE.sub("", body.strip(" ,"))
    # "the formula that the commission", "Statutes, the Department of Revenue": keep what follows the last lead-in.
    body = re.split(r"(?:,|\bthat)\s+(?:the|each|a|an)\s+", body, flags=re.IGNORECASE)[-1]
    body = re.sub(r"^(?:the|each|a|an)\s+", "", body, flags=re.IGNORECASE).strip(" ,")
    if re.search(r"\b(?:shall|may|must)\b", body, re.IGNORECASE):
        return None
    return body or None


def find_rule_delegations(text: str) -> list[RuleDelegation]:
    """Delegations in `text`, in order, each sentence once. Deleted text is ignored."""
    if not text:
        return []
    kept = _DELETED.sub(" ", text)
    out: list[RuleDelegation] = []
    seen: set[str] = set()
    # Work per clause so the "added" state is known: split on the markup tokens and sentence ends.
    for m in re.finditer(r"\[added:\s*(?P<added>[^\]]*)\]|(?P<plain>[^\[\]]+)", kept):
        added = m.group("added") is not None
        chunk = m.group("added") if added else m.group("plain")
        if not chunk or not chunk.strip():
            continue
        for sentence in re.split(r"(?<=[.;:])\s+", chunk):
            clean = _clean(sentence)
            if not clean or clean in seen:
                continue
            hit = _DELEGATION.search(clean)
            if hit:
                out.append(RuleDelegation(_agency(hit.group("body")), hit.group("modal").lower(), added, clean[:400]))
                seen.add(clean)
            elif _BARE.search(clean):
                out.append(RuleDelegation(None, _BARE.search(clean).group("modal").lower(), added, clean[:400]))
                seen.add(clean)
    return out
