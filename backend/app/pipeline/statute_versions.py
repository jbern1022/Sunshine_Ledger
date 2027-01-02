"""Each statute section a bill changes, as it read before and as it would read after.

Florida bills reprint an amended section with deletions struck through and additions underlined; stored text
keeps them as `[deleted: …]` and `[added: …]`. Dropping one kind and unwrapping the other gives each version.
Only what the bill reprints is shown: a bill that amends subsection (7) reprints subsection (7), not the whole
section. Pure functions, no database and no model.
"""

from __future__ import annotations

import re

_BILL_SECTION = re.compile(r"(?m)^\s*Section\s+(\d+)\.(?!\d)")
_CHANGE = re.compile(
    r"\b(?:section|s\.)\s+(?P<statute>\d+\.\d+),\s+Florida\s+Statutes,?[^:.]*?\b"
    r"(?:(?P<verb>amended|created|reenacted)\s+to\s+read:|(?P<repealed>repealed)\s*\.)",
    re.IGNORECASE,
)
_ADDED = re.compile(r"\[added:\s*([^\]]*)(?:\]|$)")
_DELETED = re.compile(r"\[deleted:\s*([^\]]*)(?:\]|$)")


def _version(body: str, drop: re.Pattern, keep: re.Pattern) -> str:
    def unwrap(m: re.Match) -> str:
        # Words are added whole; keep them apart from the word they follow.
        glued = m.start() > 0 and m.string[m.start() - 1].isalnum() and m.group(1)[:1].isalnum()
        return " " + m.group(1) if glued else m.group(1)

    text = keep.sub(unwrap, drop.sub("", body))
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" +([,;:.])", r"\1", text)
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def statute_versions(full_text: str | None) -> list[dict]:
    """[{bill_section, statute, action, before, after}] in bill order. Empty when the text has no markers, since
    then nothing says what changed."""
    if not full_text or ("[added:" not in full_text and "[deleted:" not in full_text):
        return []
    headings = list(_BILL_SECTION.finditer(full_text))
    out: list[dict] = []
    for i, heading in enumerate(headings):
        end = headings[i + 1].start() if i + 1 < len(headings) else len(full_text)
        change = _CHANGE.search(full_text, heading.end(), min(end, heading.end() + 600))
        if not change:
            continue
        action = "repealed" if change["repealed"] else change["verb"].lower()
        body = "" if action == "repealed" else full_text[change.end():end]
        out.append({
            "bill_section": int(heading.group(1)),
            "statute": change["statute"],
            "action": action,
            "before": "" if action == "created" else _version(body, _ADDED, _DELETED),
            "after": _version(body, _DELETED, _ADDED),
        })
    return out


def online_sunshine_url(statute: str) -> str:
    """The Legislature's own page for a section of the Florida Statutes."""
    chapter, _, section = statute.partition(".")
    low = int(chapter) // 100 * 100
    return (
        "http://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute"
        f"&URL={low:04d}-{low + 99:04d}/{int(chapter):04d}/Sections/{int(chapter):04d}.{section}.html"
    )
