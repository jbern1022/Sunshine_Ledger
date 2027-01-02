"""Pure text helpers for the bill layers pipeline -- no model, no DB.

Everything the page must be able to trust is enforced here in code rather
than asked of the model in a prompt: a Bill Says quote must appear word for
word in the bill text, a Sunshine Ledger expected effect must cite a bill
section that exists and use conditional wording.

Staff-analysis heading strings were sampled from production on 2026-09-23:
4,203 of 4,308 analyses match either the Senate or the House format below.
"""

from __future__ import annotations

import difflib
import re

from app.pipeline.text_cleanup import strip_page_artifacts  # noqa: F401 -- re-exported

_WS = re.compile(r"\s+")
_NAV_LINE = re.compile(r"(?m)^\s*JUMP TO SUMMARY ANALYSIS RELEVANT INFORMATION\s*$\n?")
# `(?!\d)` keeps a statute citation like "Section 316.1895, F.S." from being
# read as a heading for section 316 -- a real heading's "Section N." is never
# followed immediately by another digit.
_BILL_SECTION = re.compile(r"(?m)^\s*Section\s+(\d+)\.(?!\d)", re.IGNORECASE)
_SECTION_REF = re.compile(r"\b(?:section|sec\.?)\s*(\d+)(?!\.\d)\b", re.IGNORECASE)
_CONDITIONAL = re.compile(
    # "May not <verb>" is ambiguous: "may not issue licenses" is how bills
    # state a prohibition (not conditional wording about an effect), but
    # "may not be able to complete the review on time" is a genuine forecast.
    # Treat "may not be/have/need (be able to)" as conditional; any other
    # "may not <verb>" is the prohibition form and doesn't count on its own.
    # Plain "may" (no "not" at all), and the other conditional cues, still do.
    r"\bmay\b(?!\s+\d{1,2}\b)(?!\s+not\b(?!\s+(?:be|have|need)\b))"
    r"|\b(?:might|could|would|(?:is|are) expected to)\b",
    re.IGNORECASE,
)
_BARE_FINDING_TOKENS = frozenset({"none", "n/a", "na", "indeterminate", "insignificant"})
# Which option of a fiscal statement's "None / Indeterminate / Insignificant"
# list a finding reports. A finding that also says "significant" (e.g. "an
# indeterminate, significant, negative fiscal impact") is a real finding,
# not a bare option, and matches nothing here.
_OPTION_KINDS = (
    ("none", re.compile(r"\bno\s+(?:[\w/-]+\s+){0,3}impact\b|\bnone\b", re.IGNORECASE)),
    ("indeterminate", re.compile(r"\bindeterminate\b", re.IGNORECASE)),
    ("insignificant", re.compile(r"\binsignificant\b", re.IGNORECASE)),
)
_SIGNIFICANT = re.compile(r"\bsignificant\b", re.IGNORECASE)

# Modal strength: a statement worded as a requirement, and bill wording that
# does / doesn't impose one.
# Negated forms ("is not required", "no longer required") state the absence
# of a requirement and don't count.
_REQUIREMENT_WORDING = re.compile(
    r"(?<!\bnot )(?<!\bno longer )\b(?:must|shall|required|requires?|requiring|mandates?|mandatory|obligated)\b",
    re.IGNORECASE,
)
# "may not" is how bills state a prohibition -- binding, not permissive.
_BILL_MANDATORY = re.compile(r"\b(?:shall|must|required|requires?|requiring|requirements?|may\s+not)\b", re.IGNORECASE)
# A weaker match than this is as likely to be the wrong sentence as the right
# one; 3-4 shared words produced false flags on H0091 and H1139 (2026-09-24).
_MODAL_MIN_OVERLAP = 5
_CLAUSE_SPLIT = re.compile(r";\s*|,\s*(?:after which|but|while|whereas|unless|except)\b|,?\s+and\s+(?=(?:any|all|each|the|a|an|can|may|must|shall|should|will|is|are|also)\b)", re.IGNORECASE)
_BILL_PERMISSIVE = re.compile(r"\b(?:should|may(?!\s+not\b))\b", re.IGNORECASE)
_TOKEN = re.compile(r"[A-Za-z']+|\d+")

_DEFINITIONS_LEAD_IN = re.compile(r"Definitions\.—")

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_CONTENT_WORD = re.compile(r"[A-Za-z']+")
_STOPWORDS = frozenset({
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "is", "are",
    "was", "were", "be", "been", "being", "by", "with", "as", "at", "that",
    "this", "these", "those", "it", "its", "shall", "will", "may", "not",
    "if", "than", "then", "which", "who", "whom", "from", "into", "such",
    "any", "all", "each", "other", "under", "upon", "about", "through",
    "must", "can", "have", "has", "had", "but", "also", "when", "while",
})

# (start, end) pairs, tried in order. Patterns are matched per line.
_EFFECT_PATTERNS = [
    (r"^\s*III\.\s*Effect of Proposed Changes:\s*$", r"^\s*IV\.\s*Constitutional Issues:"),
    (r"^\s*EFFECT OF THE BILL:\s*$", r"^\s*(?:FISCAL OR ECONOMIC IMPACT:|RELEVANT INFORMATION)\s*$"),
]
_FISCAL_PATTERNS = [
    (r"^\s*V\.\s*Fiscal Impact Statement:\s*$", r"^\s*VI\.\s*Technical Deficiencies:"),
    (r"^\s*FISCAL OR ECONOMIC IMPACT:\s*$", r"^\s*RELEVANT INFORMATION\s*$"),
    (r"^\s*Fiscal or Economic Impact:\s*$", r"^\s*(?:JUMP TO SUMMARY.*|ANALYSIS)\s*$"),
]


def normalize_ws(s: str) -> str:
    return _WS.sub(" ", s).strip()


_DELETED_BEFORE_PUNCT = re.compile(r" ?\[deleted:[^\]]*\](?=[,.;:)])")
_DELETED = re.compile(r"\[deleted:[^\]]*\]")
_ADDED = re.compile(r"\[added:\s*([^\]]*)\]")
_DELETED_UNTERMINATED = re.compile(r"\s?\[deleted:[^\]]*$")
_ADDED_UNTERMINATED = re.compile(r"\[added:\s*([^\]]*)$")
_DOUBLE_SPACE = re.compile(r"[ \t]{2,}")


def law_as_amended(text: str) -> str:
    """The text of the law as it will read once this bill takes effect.

    Drops `[deleted: ...]` spans entirely and unwraps `[added: ...]` spans to
    their contents. Line structure (including "Section N." headings at line
    start) is preserved; only the extra whitespace a deletion leaves behind
    is collapsed -- a run of double spaces, or a single space stranded right
    before a `, . ; : )` when the deleted marker sat directly against that
    punctuation. Ordinary spacing elsewhere in the text, not adjacent to a
    removed marker, is never touched.

    A marker cut off by truncation -- an opening `[deleted:` or `[added:`
    with no closing `]` -- never leaks its fragment: an unterminated deleted
    fragment is dropped, an unterminated added fragment is unwrapped.
    """
    text = _DELETED_BEFORE_PUNCT.sub("", text)
    text = _DELETED.sub("", text)
    text = _ADDED.sub(lambda m: m.group(1), text)
    text = _DELETED_UNTERMINATED.sub("", text)
    text = _ADDED_UNTERMINATED.sub(lambda m: m.group(1), text)
    return _DOUBLE_SPACE.sub(" ", text)


GENERIC_GROUP = re.compile(r"^(?:anyone|any\s+person|persons?|people|everyone|individuals?)$", re.IGNORECASE)
# A quoted term followed by "means"/"includes", with no rule wording before
# the term: '(48) "Spacing" means ...', 'As used in this section, the term
# "resilient building" means ...'.
_DEFINITION_QUOTE = re.compile(
    r"^(?:(?!\b(?:shall|must|may|unlawful|commits|prohibited)\b)[^\"\u201c\u201d]){0,200}?"
    r"[\"\u201c][^\"\u201c\u201d]{1,80}[\"\u201d]"
    r"(?:\s*(?:,|or|and)\s*[\"\u201c][^\"\u201c\u201d]{1,80}[\"\u201d])*"  # '"Person" or "entity"'
    r"(?:\s*,[^.,]{0,80},)?(?:\s+(?:system|gateway))?"
    r"\s+(?:means?|includes|has\s+the\s+same\s+meaning)\b",
    re.IGNORECASE,
)


def is_bare_definition(item: dict) -> bool:
    """A definition filed under the catch-all group. It says what a word
    means, not who is affected (Gate 5, H.B. 527: three of them under
    "Anyone"). A definition tied to a named group is kept."""
    if not GENERIC_GROUP.match(str(item.get("group") or "").strip()):
        return False
    return bool(_DEFINITION_QUOTE.search(str(item.get("quote") or "")))


def _is_substantive_quote(quote: str) -> bool:
    """False for a quote that carries no substance on its own: anything
    that trails off with a colon, a "393.063 Definitions.—" lead-in (even
    without a trailing colon -- it only ever introduces a list of defined
    terms, never states one on its own), or a fragment too short to stand
    as a provision by itself.
    """
    if quote.endswith(":") or quote.endswith(":—"):
        return False
    # A statute catchline ("119.0712 Executive branch agency-specific
    # exemptions ... records.—") is a heading, not a provision.
    if quote.endswith(".—") or quote.endswith(".-"):
        return False
    if _DEFINITIONS_LEAD_IN.search(quote):
        return False
    if len(quote.split()) < 6:
        return False
    return True


# Curly quotes and dashes the model may swap for their plain forms (or the
# other way round). Every entry maps one character to one character, so an
# index into the folded text is an index into the original too.
# Matching only (the bill's own characters are published): curly and
# straight, single and double quotes are one character, as are dashes.
# HB 1389: '0-120 percent AMI.' for "0-120 percent AMI." (2026-10-03).
_QUOTE_FOLD = str.maketrans({"\u201c": '"', "\u201d": '"', "\u2018": '"', "\u2019": '"', "'": '"',
                             "\u2014": "-", "\u2013": "-"})


def _repair_mojibake(s: str) -> str:
    """Undo UTF-8 read as Windows-1252 ("â€™" for "’"), which the model
    sometimes emits for curly quotes and dashes."""
    if "\u00e2\u20ac" not in s and "\u00c3" not in s:
        return s
    # Per character: bytes 0x81/0x8d/0x8f/0x90/0x9d have no Windows-1252
    # character, so those come through as the Latin-1 control character.
    raw = bytearray()
    for ch in s:
        try:
            raw += ch.encode("cp1252")
        except UnicodeError:
            try:
                raw += ch.encode("latin-1")
            except UnicodeError:
                return s  # a real non-Latin character: not mojibake
    try:
        return raw.decode("utf-8")
    except UnicodeError:
        return s


def _find_ignoring_commas(quote: str, folded: str) -> tuple[int, int] | None:
    """(start, end) in `folded` of `quote` when the two differ only in
    commas (HB 1389, 2026-10-03: "practice, it must issue" for the amended
    "practice it must issue") or in a space after a hyphen between two
    letters (HB 1389, 2026-10-27: the PDF wraps "one-quarter" across a
    line, which reads "one- quarter" once whitespace is collapsed). Words,
    their order and other punctuation must still match; the caller
    publishes the bill's own span."""
    def strip(s: str) -> tuple[str, list[int]]:
        out, index = [], []
        for i, ch in enumerate(s):
            if ch == ",":
                continue
            if ch == " " and out and out[-1] == " ":
                continue
            # "one- quarter" matches "one-quarter". Both sides are stripped the
            # same way, so a suspended hyphen ("pre- and post-") still matches
            # only itself.
            if ch == " " and len(out) >= 2 and out[-1] == "-" and out[-2].isalpha() and s[i + 1:i + 2].isalpha():
                continue
            out.append(ch)
            index.append(i)
        return "".join(out), index

    needle, _ = strip(quote)
    hay, index = strip(folded)
    if not needle.strip(" "):
        return None
    at = hay.find(needle.strip(" "))
    if at < 0 and needle[:1].isalpha():
        at = hay.find((needle[0].swapcase() + needle[1:]).strip(" "))
    if at < 0:
        return None
    end = at + len(needle.strip(" ")) - 1
    return index[at], index[end] + 1


# -- Metes-and-bounds boundary descriptions ---------------------------------
# Local bills creating or changing a special district restate its boundary as
# a survey description ("BEGINNING WHERE ...; THENCE NORTH ...; THENCE ...
# TO THE POINT OF BEGINNING"), often tens of thousands of characters. Shown to
# the model it was quoted as a "provision", the quote ran past the output cap
# inside the first item and the bill failed every night (H0509 Collier
# Mosquito Control District, H4021, H4025, H4031, H4059, H4091, H4095, since
# 2026-11-19 at least). A boundary says WHERE, never WHO or WHAT CHANGES, so
# the layers get a placeholder in its place, and a quote that contains the
# placeholder is never accepted (verify_quotes).

BOUNDARY_PLACEHOLDER_PREFIX = "[Boundary description omitted:"
_THENCE = re.compile(r"\bthence\b", re.I)
_BOUNDARY_START = re.compile(r"\b(beginning|commenc(?:e|ing))\b", re.I)
_BOUNDARY_END = re.compile(r"\b(?:point|place) of beginning\b[^.;\n]*[.;]?", re.I)
_MIN_THENCE = 5
_MAX_GAP = 1500       # chars between consecutive THENCE calls in one description
_LOOKAROUND = 2000    # how far to look for its BEGINNING / POINT OF BEGINNING
_MIN_ELIDED = 1000    # shorter runs are left as they are


def elide_boundary_descriptions(text: str) -> str:
    """Replace each long run of THENCE survey calls with a one-line placeholder
    that says how much was left out. Text without such runs comes back
    unchanged (same string), so bills without boundaries are unaffected."""
    hits = [m.start() for m in _THENCE.finditer(text)]
    if len(hits) < _MIN_THENCE:
        return text
    runs: list[list[int]] = [[hits[0]]]
    for h in hits[1:]:
        if h - runs[-1][-1] <= _MAX_GAP:
            runs[-1].append(h)
        else:
            runs.append([h])
    spans: list[tuple[int, int]] = []
    for run in runs:
        if len(run) < _MIN_THENCE:
            continue
        first, last = run[0], run[-1]
        lo = max(0, first - _LOOKAROUND)
        starts = list(_BOUNDARY_START.finditer(text, lo, first))
        if starts:
            start = starts[-1].start()
        else:  # no BEGINNING: from the end of the previous line or clause
            cut = max(text.rfind("\n", lo, first), text.rfind(":", lo, first), text.rfind(";", lo, first))
            start = cut + 1 if cut >= 0 else first
        end_m = _BOUNDARY_END.search(text, last, last + _LOOKAROUND)
        if end_m:
            end = end_m.end()
        else:
            stops = [i for i in (text.find(".", last), text.find("\n", last)) if i >= 0]
            end = (min(stops) + 1) if stops else len(text)
        while start < end and text[start] in " \t":
            start += 1
        if end - start >= _MIN_ELIDED:
            spans.append((start, end))
    if not spans:
        return text
    out, pos = [], 0
    for start, end in spans:
        out.append(text[pos:start])
        out.append(f"{BOUNDARY_PLACEHOLDER_PREFIX} {end - start:,} characters]")
        pos = end
    out.append(text[pos:])
    return "".join(out)


def verify_quotes(candidates: list[dict], text: str) -> tuple[list[dict], list[dict]]:
    """Keep only quotes that appear verbatim in `text` and that carry enough
    substance to stand as a provision on their own.

    "Verbatim" tolerates whitespace, curly-vs-straight quotes and dashes,
    mojibake in the model's output, the case of the first letter
    ("a municipality may not ..." for "A municipality ...": HB 1389,
    2026-10-02), and commas -- nothing else. A kept quote is
    replaced by the text's own characters, so what's published is always
    exactly what the bill says.

    `text` must be exactly what the model was shown (the truncated text), so
    a quote from beyond the truncation point is dropped too.
    """
    haystack = normalize_ws(text)
    folded = haystack.translate(_QUOTE_FOLD)
    kept: list[dict] = []
    dropped: list[dict] = []
    for c in candidates:
        quote = normalize_ws(_repair_mojibake(c.get("quote") or ""))
        at = folded.find(quote.translate(_QUOTE_FOLD)) if quote else -1
        if at < 0 and quote[:1].isalpha():
            at = folded.find((quote[0].swapcase() + quote[1:]).translate(_QUOTE_FOLD))
        if at >= 0:
            quote = haystack[at:at + len(quote)]
        elif quote:
            span = _find_ignoring_commas(quote.translate(_QUOTE_FOLD), folded)
            if span:
                at = span[0]
                quote = haystack[span[0]:span[1]]
        if BOUNDARY_PLACEHOLDER_PREFIX in quote:
            at = -1  # the placeholder is ours, not the bill's (elide_boundary_descriptions)
        if at >= 0 and _is_substantive_quote(quote):
            kept.append({**c, "quote": quote})
        else:
            dropped.append(c)
    return kept, dropped


def bill_section_numbers(text: str) -> set[str]:
    return set(_BILL_SECTION.findall(text))


def section_number(ref: str | None) -> str | None:
    if not ref:
        return None
    m = _SECTION_REF.search(ref)
    return m.group(1) if m else None


def quote_position(quote: str, text: str) -> int | None:
    """Where `quote` starts in `text`, tolerating whitespace differences (as
    verification does). The search runs against the original text, so
    offsets and line-anchored patterns still mean what they say."""
    q = normalize_ws(quote)
    if not q:
        return None
    m = re.search(r"\s+".join(re.escape(word) for word in q.split()), text)
    return m.start() if m else None


def section_for_quote(quote: str, text: str) -> str | None:
    """The last bill section heading ("Section N.") before `quote` in `text`."""
    pos = quote_position(quote, text)
    if pos is None:
        return None
    headings = _BILL_SECTION.findall(text[:pos])
    return f"Section {headings[-1]}" if headings else None


# R6 (HB 1389 validation): a Florida bill section that amends a statute
# opens "Section 1. Paragraphs (a) ... of subsection (7) of section
# 125.01055, Florida Statutes, are amended to read:"; the reader's
# reference is s. 125.01055(7)(a)1., not "Section 1".
_AMENDED_STATUTE = re.compile(
    r"\b(?:section|s\.)\s+(\d+\.\d+),\s+Florida\s+Statutes,?[^:]*?\b(?:amended|created|reenacted)\s+to\s+read:",
    re.IGNORECASE,
)
# Subsection (7), paragraph (a), subparagraph 1., sub-subparagraph a. at the
# start of a line. "s. 170.201" is a citation, not sub-subparagraph "s.".
_LABELS = re.compile(r"(?m)^\s*(\(\d+\))?(\([a-z]{1,2}\))?(\d+\.(?=\s))?([a-z]\.(?=\s(?!\d)))?")


def _label_depths(law: str, line_start: int) -> list[tuple[int, str]]:
    m = _LABELS.match(law, line_start)
    return [(depth, label) for depth, label in enumerate(m.groups() if m else ()) if label]


def _statute_parts(law: str, pos: int) -> tuple[str, list[str | None]] | None:
    """(statute number, [subsection, paragraph, subparagraph,
    sub-subparagraph]) in force at `pos`, or None outside an amended statute."""
    headings = [m for m in _BILL_SECTION.finditer(law) if m.start() <= pos]
    if not headings:
        return None
    statute = _AMENDED_STATUTE.search(law, headings[-1].start(), pos)
    if not statute or "\n" not in law[statute.end():pos]:
        return None
    levels: list[str | None] = [None, None, None, None]
    line_start = law.index("\n", statute.end()) + 1
    while line_start <= pos:
        for depth, label in _label_depths(law, line_start):
            levels[depth] = label
            levels[depth + 1:] = [None] * (3 - depth)
        nxt = law.find("\n", line_start)
        if nxt == -1:
            break
        line_start = nxt + 1
    return statute.group(1), levels


def statute_at(law: str, pos: int | None) -> str | None:
    """The statutory citation in force at `pos` in `law`: the statute the
    enclosing bill section amends, plus the subdivision labels seen since.
    None for a free-standing section (no "Florida Statutes ... to read:")."""
    parts = None if pos is None else _statute_parts(law, pos)
    if parts is None:
        return None
    statute, levels = parts
    return "s. " + statute + "".join(label for label in levels if label)


def within(ref: str | None, scope: str) -> bool:
    """Whether citation `ref` falls under `scope` ("s. 125.01055(7)(a)1."
    under "s. 125.01055(7)"; "Section 2" only under itself)."""
    if not ref:
        return False
    if ref == scope:
        return True
    return ref.startswith(scope) and scope.startswith("s. ") and (scope[-1] in ")." or ref[len(scope)] == "(")


def section_at(law: str, pos: int) -> str | None:
    """"Section N" for the bill section in force at `pos`."""
    headings = _BILL_SECTION.findall(law[: pos + 1])
    return f"Section {headings[-1]}" if headings else None


def unit_scope(law: str, pos: int, unit: str) -> list[str]:
    """What "this section/subsection/paragraph/subparagraph" at `pos`
    governs: a statute citation cut to that level ("s. 125.01055(7)"), or
    the bill section when it amends no statute."""
    parts = _statute_parts(law, pos)
    if parts:
        statute, levels = parts
        depth = _UNIT_DEPTH[unit.lower()]
        return ["s. " + statute + "".join(label for label in levels[:depth] if label)]
    section = section_at(law, pos)
    return [section] if section else []


# R4 (HB 1389 validation): "This subsection does not apply to: 1. Airport-
# impacted areas ... 7. Any portion of a property encumbered by a recorded
# conservation easement" limits every rule in subsection (7).
_EXCLUSION = re.compile(
    r"\b(?P<subject>This\s+(?P<unit>section|subsection|paragraph|subparagraph)"
    r"|(?:Sections?|ss?\.)\s+(?P<cites>\d+\.\d+[\w()]*(?:,?\s+(?:and|or)\s+\d+\.\d+[\w()]*)*))"
    r"\s+(?:does|do|shall)\s+not\s+apply\s+to\b",
    re.IGNORECASE,
)
_UNIT_DEPTH = {"section": 0, "subsection": 1, "paragraph": 2, "subparagraph": 3}
# A sentence's end; "s. 333.03" and "ss. 380.055" are citations.
_SENTENCE_END = re.compile(r"(?<!\bs)(?<!\bss)\.(?=\s|$)")


def _line_start(text: str, pos: int) -> int:
    return text.rfind("\n", 0, pos) + 1


def _list_end(law: str, lead_start: int, colon: int) -> int:
    """End of the list a lead-in ending at `colon` introduces: the next line
    labeled at the lead-in's level or above, or the next bill section."""
    lead = _label_depths(law, _line_start(law, lead_start))
    lead_depth = max(d for d, _ in lead) if lead else None
    line = law.find("\n", colon)
    while line != -1:
        line += 1
        if line >= len(law) or _BILL_SECTION.match(law, line):
            return line
        labels = _label_depths(law, line)
        if labels:
            if lead_depth is None:
                lead_depth = labels[0][0] - 1
            if labels[0][0] <= lead_depth:
                return line
        line = law.find("\n", line)
    return len(law)


def _exclusion_end(law: str, m: re.Match) -> int:
    """End of an exclusion: its sentence, or -- when it introduces a list
    ("does not apply to:") -- the list."""
    colon = law.find(":", m.end())
    sentence = _SENTENCE_END.search(law, m.end())
    stop = sentence.end() if sentence else len(law)
    if colon == -1 or colon > stop:
        return stop
    return _list_end(law, m.start(), colon)


def with_its_list(quote: str, text: str) -> str | None:
    """A quote that ends in a list's lead-in ("... do not apply to any of the
    following, unless ...:") extended through the list, as it reads in
    `text`; None when the quote isn't a lead-in found there. HB 1389's s.
    333.03(5) airport provision was proposed this way and dropped as a bare
    lead-in (2026-10-03)."""
    q = normalize_ws(quote)
    if not q.endswith(":"):
        return None
    m = re.search(r"\s+".join(re.escape(word) for word in q.split()), text)
    if not m:
        return None
    pos, colon = m.start(), m.end() - 1
    end = _list_end(text, pos, colon)
    block = text[pos:end].strip()
    return block if len(block) > len(q) else None


def applicability_exclusions(law: str) -> list[dict]:
    """Each "does not apply to" provision in `law`: the citations it governs
    ("s. 125.01055(7)", or "Section 3" in a section amending no statute) and
    its quote."""
    found = []
    for m in _EXCLUSION.finditer(law):
        if m.group("cites"):
            scopes = ["s. " + c for c in re.findall(r"\d+\.\d+[\w()]*", m.group("cites"))]
        else:
            scopes = unit_scope(law, m.start(), m.group("unit"))
        if scopes:
            found.append({"scopes": scopes, "quote": law[m.start():_exclusion_end(law, m)].strip()})
    return found


# R5 (HB 1389 validation): an entry can rest on law the bill leaves as is.
# Private-use sentinels ride through law_as_amended: inserted text between
# _IN and _OUT, a deletion point at _DEL.
_IN, _OUT, _DEL = "\ue000", "\ue001", "\ue002"


def change_regions(raw: str) -> tuple[str, list[tuple[int, int]]]:
    """law_as_amended(raw), plus where in it the bill changed something:
    (start, end) of each inserted span, and (p, p) where text was deleted."""
    marked = re.sub(r" ?\[deleted:", lambda m: _DEL + m.group(0), raw)
    marked = re.sub(r"\[added:\s*([^\]]*)\]", lambda m: f"[added: {_IN}{m.group(1)}{_OUT}]", marked)
    marked = re.sub(r"\[added:\s*([^\]]*)$", lambda m: f"[added: {_IN}{m.group(1)}", marked)
    marked = law_as_amended(marked)
    plain: list[str] = []
    regions: list[tuple[int, int]] = []
    start = None
    for ch in marked:
        if ch == _IN:
            start = len(plain)
        elif ch == _OUT and start is not None:
            regions.append((start, len(plain)))
            start = None
        elif ch == _DEL:
            regions.append((len(plain), len(plain)))
        else:
            plain.append(ch)
    if start is not None:
        regions.append((start, len(plain)))
    return "".join(plain), regions


def restates_existing_law(law: str, regions: list[tuple[int, int]], quote: str) -> bool:
    """True when `quote` sits in a section that amends a statute, that
    section shows changes elsewhere, and none of them touch the quote. A
    created section, or a bill with no change markers, is never "existing"."""
    q = normalize_ws(quote)
    m = re.search(r"\s+".join(re.escape(word) for word in q.split()), law) if q else None
    if not m or not regions:
        return False
    headings = list(_BILL_SECTION.finditer(law))
    before = [h for h in headings if h.start() <= m.start()]
    if not before:
        return False
    sec_start = before[-1].start()
    after = [h.start() for h in headings if h.start() > m.start()]
    sec_end = after[0] if after else len(law)
    statute = _AMENDED_STATUTE.search(law, sec_start, m.start())
    if not statute or not re.search(r"\bamended\s+to\s+read:", statute.group(0), re.IGNORECASE):
        return False
    if not any(sec_start <= a <= sec_end for a, _ in regions):
        return False
    return not any(a <= m.end() and b >= m.start() for a, b in regions)


_ADDED_SPAN = re.compile(r"\[added:\s*([^\]]*)(?:\]|$)")
_DELETED_SPAN = re.compile(r"\[deleted:\s*([^\]]*)(?:\]|$)")
_STATUTE_REF = re.compile(r"\bsection\s+(\d+\.\d+)", re.IGNORECASE)
DIGEST_SPAN_CHARS = 240
DIGEST_MAX_CHARS = 7000


def _clip(s: str, n: int = DIGEST_SPAN_CHARS) -> str:
    s = normalize_ws(s)
    return s if len(s) <= n else s[: n - 1].rstrip() + "\u2026"


def _worth_listing(span: str) -> bool:
    """Skip numbering and punctuation fragments ("3.", ";", ", and")."""
    return len(re.findall(r"[A-Za-z]{3,}", span)) >= 2


def changes_digest(raw: str, max_chars: int = DIGEST_MAX_CHARS) -> str | None:
    """What each section of a marked-up bill changes, one line per section,
    from the bill's own [added: ...] / [deleted: ...] markers; None when the
    text has no markers (nothing to separate).

    A bill that amends the Live Local Act is mostly existing law with a few
    insertions, and a model reading the whole text summarizes the existing
    law as the bill's work (HB 1389 audit, 2026-12-01, root cause R1). This
    digest is shown to it first, with the rule that unmarked wording is law
    the bill leaves as is. A section with no markers in a bill that has them
    elsewhere is listed too, so the summary sees the whole act's scope (R2).
    """
    if not (_ADDED_SPAN.search(raw) or _DELETED_SPAN.search(raw)):
        return None
    heads = list(_BILL_SECTION.finditer(raw))
    if not heads:
        return None
    lines: list[str] = []
    for i, h in enumerate(heads):
        body = raw[h.end(): heads[i + 1].start() if i + 1 < len(heads) else len(raw)]
        statute = _STATUTE_REF.search(body[:300])
        label = f"Section {h.group(1)}" + (f" (amends or creates s. {statute.group(1)})" if statute else "")
        added = [_clip(x) for x in _ADDED_SPAN.findall(body) if _worth_listing(x)]
        removed = [_clip(x) for x in _DELETED_SPAN.findall(body) if _worth_listing(x)]
        if not added and not removed:
            lines.append(f"{label}: no marked changes; begins: \"{_clip(body, 160)}\"")
            continue
        parts = []
        if added:
            parts.append("ADDS " + " | ".join(f"\"{x}\"" for x in added[:6]) + (f" (+{len(added) - 6} more)" if len(added) > 6 else ""))
        if removed:
            parts.append("REMOVES " + " | ".join(f"\"{x}\"" for x in removed[:4]) + (f" (+{len(removed) - 4} more)" if len(removed) > 4 else ""))
        lines.append(f"{label}: " + "; ".join(parts))
    out = "\n".join(lines)
    return out if len(out) <= max_chars else out[: max_chars - 1].rstrip() + "\u2026"


DIGEST_RULE = (
    "Changes this bill makes, by section (only the wording the bill marks as added or removed):\n{digest}\n\n"
    "Wording in the text above that carries no [added] or [deleted] marker is existing law the bill leaves unchanged. "
    "Describe what the list above changes, covering every section it lists. Do not describe unchanged wording as "
    "something the bill does; if you need it for context, call it existing law."
)


def with_changes_digest(prompt: str, raw: str) -> str:
    """`prompt`, with the changes digest and its rule added after the line
    that explains the [added]/[deleted] markers. Unchanged when the text has
    no markers or the prompt has no such line."""
    digest = changes_digest(raw)
    marker = re.search(r"(?m)^In the text, \[deleted:[^\n]*$", prompt)
    if digest is None or marker is None:
        return prompt
    return prompt[: marker.end()] + "\n\n" + DIGEST_RULE.format(digest=digest) + prompt[marker.end():]


def describes_unchanged_law(statement: str, raw: str) -> bool:
    """True when `statement` presents law the bill leaves as is as something
    the bill does.

    Each clause of the statement is matched to the sentence of the amended law
    sharing the most content words and numbers (at least _MODAL_MIN_OVERLAP in
    common). The clause is flagged when that sentence sits in a section that
    amends a statute, the section shows changes elsewhere, and none of them
    touch the sentence (`restates_existing_law`). If any equally close
    sentence is changed text, the clause isn't flagged. A bill with no
    change markers, or a created section, is never flagged.

    Found 2026-12-01 (HB 1389 audit, ledger W1, W2a, IA1, IA2): the Live
    Local Act's existing 40 percent / 30 year rule and its one-mile height
    rule were summarized as what the bill requires.
    """
    law, regions = change_regions(raw)
    if not regions:
        return False
    spans: list[tuple[str, int, int]] = []
    pos = 0
    for m in _SENTENCE_SPLIT.finditer(law):
        spans.append((law[pos:m.start()], pos, m.start()))
        pos = m.end()
    spans.append((law[pos:], pos, len(law)))
    # Only the operative text (from the first "Section N." heading on): the
    # bill's title summary paraphrases and isn't the law.
    first = _BILL_SECTION.search(law)
    start = first.start() if first else 0
    spans = [(t, a, b) for t, a, b in spans if t.strip() and a >= start]
    for clause in _CLAUSE_SPLIT.split(normalize_ws(statement)):
        tokens = _match_tokens(clause)
        best_score = 0
        best: list[str] = []
        for text, _a, _b in spans:
            score = len(tokens & _match_tokens(text))
            if score > best_score:
                best_score, best = score, [text]
            elif score == best_score and score:
                best.append(text)
        if best_score < _MODAL_MIN_OVERLAP:
            continue
        if all(restates_existing_law(law, regions, sentence) for sentence in best):
            return True
    return False


def is_conditional(statement: str) -> bool:
    return bool(_CONDITIONAL.search(statement))


def _content_words(s: str) -> set[str]:
    return {
        w.lower() for w in _CONTENT_WORD.findall(s)
        if len(w) > 3 and w.lower() not in _STOPWORDS
    }


def _match_tokens(s: str) -> set[str]:
    """Content words plus numbers -- "6" vs "13 through 17" is often what
    tells two similar bill sentences apart."""
    return {
        t.lower() for t in _TOKEN.findall(s)
        if t.isdigit() or (len(t) > 3 and t.lower() not in _STOPWORDS)
    }


def overstates_modal(statement: str, text: str) -> bool:
    """True when `statement` describes as a requirement something the bill
    only recommends or permits.

    Each clause of the statement that uses requirement wording ("must",
    "requires", ...) is matched to the bill sentence sharing the most
    content words and numbers (at least 5 in common). Only the operative text (from the first
    "Section N." heading on) is searched: a bill's title summary paraphrases
    ("requiring a caregiver to ...") and isn't the law. A clause is flagged
    when that sentence says "should" or "may" without any
    "shall"/"must"/"required" of its own. Ties are resolved in the
    statement's favour: if any equally close sentence is mandatory, the
    clause isn't flagged. Found 2026-09-24: H0763's "Caregivers should
    provide ... beginning when the child attains 6 years of age, a weekly
    cash allowance" was restated as "Caregivers must provide a weekly cash
    allowance to children aged 6 and older".
    """
    amended = law_as_amended(text)
    first_section = _BILL_SECTION.search(amended)
    if first_section:
        amended = amended[first_section.start():]
    sentences = [normalize_ws(x) for x in _SENTENCE_SPLIT.split(amended)]
    sentences = [x for x in sentences if x]
    for clause in _CLAUSE_SPLIT.split(normalize_ws(statement)):
        if _REQUIREMENT_WORDING.search(clause) and _clause_overstates(clause, sentences):
            return True
    return False


def _clause_overstates(clause: str, sentences: list[str]) -> bool:
    tokens = _match_tokens(clause)
    best_score = 0
    best: list[str] = []
    for sentence in sentences:
        score = len(tokens & _match_tokens(sentence))
        if score > best_score:
            best_score, best = score, [sentence]
        elif score == best_score and score:
            best.append(sentence)
    if best_score < _MODAL_MIN_OVERLAP:
        return False
    if any(_BILL_MANDATORY.search(s) for s in best):
        return False
    return any(_BILL_PERMISSIVE.search(s) for s in best)


# "AUTHORIZING THE EXECUTIVE DIRECTOR TO SUBMIT": who is authorized, to do what.
# "AUTHORIZING AND DIRECTING" imposes a duty, so it is left out.
_TITLE_AUTHORIZES = re.compile(
    r"\bauthoriz\w*\s+(?!and\s+(?:direct|requir))(?:the\s+|its\s+)?([a-z][a-z .'&-]{1,60}?)\s+to\s+([a-z]+)\b",
    re.IGNORECASE,
)


def overstates_title_modal(statement: str, title: str) -> bool:
    """True when a record known only by its title is summarized as requiring
    something the title only authorizes.

    The title names who is authorized to do what ("AUTHORIZING THE EXECUTIVE
    DIRECTOR TO SUBMIT ..."); the statement is flagged only when it says that
    same person is required or directed to do that same thing ("requires the
    Executive Director to submit", "the Executive Director must submit"). A
    word-overlap match like overstates_modal's was tried first and flagged 37
    of 9,138 title-only items, nearly all wrongly (a code violation's "obtain a
    permit" read as permission). Found 2026-11-27 (accuracy re-run #10): Miami
    R-26-0321.
    """
    flat = normalize_ws(statement)
    flat_title = normalize_ws(title or "")
    for m in _TITLE_AUTHORIZES.finditer(flat_title):
        if re.search(r"\b(?:direct\w*|requir\w*)\s+and\s+$", flat_title[max(0, m.start() - 30):m.start()], re.IGNORECASE):
            continue  # "DIRECTING AND AUTHORIZING": a duty too
        actor = r"\s+".join(re.escape(w) for w in m.group(1).split())
        verb = re.escape(m.group(2))
        required = (
            rf"\b(?:requir\w*|direct\w*|mandat\w*|obligat\w*)\s+(?:that\s+)?(?:the\s+|its\s+)?{actor}\s+(?:to\s+)?{verb}\b"
            rf"|\b{actor}\s+(?:must|shall|(?:is|will\s+be)\s+required\s+to)\s+{verb}\b"
        )
        if re.search(required, flat, re.IGNORECASE):
            return True
    return False


def restates_bill(statement: str, text: str) -> bool:
    """True when `statement` is a near-paraphrase of a sentence the bill
    already contains (often the bill's own wording with "may" inserted),
    rather than a description of a consequence. Compared against the law as
    amended, since that is the wording a genuine consequence must not just
    echo back.

    Candidate sentences are prefiltered before the O(n*m) `SequenceMatcher`
    comparison, so this stays fast even on a long (~12,000 char) bill:
    they must share >= 3 content words; their lengths must be close enough
    that a 0.6 ratio is possible at all (`ratio()` is at most
    2*min(len)/(len_a+len_b)); and the cheap `quick_ratio()` upper bound
    must reach 0.6 before the real `ratio()` runs.
    """
    stmt = normalize_ws(statement)
    stmt_words = _content_words(stmt)
    if len(stmt_words) < 3:
        return False
    stmt_lower = stmt.lower()
    for sentence in _SENTENCE_SPLIT.split(law_as_amended(text)):
        sentence = normalize_ws(sentence)
        if not sentence:
            continue
        if len(stmt_words & _content_words(sentence)) < 3:
            continue
        # autojunk=False: SequenceMatcher's default autojunk heuristic
        # treats any character making up >1% of a sequence >= 200 chars as
        # "popular" and excludes it from matching blocks. Ordinary English
        # prose easily crosses that threshold (spaces, common letters), which
        # collapses the ratio for exactly the long, near-identical sentences
        # this guard exists to catch.
        len_a, len_b = len(stmt_lower), len(sentence)
        if 2 * min(len_a, len_b) / (len_a + len_b) < 0.6:
            continue  # lengths alone rule out a 0.6 ratio
        matcher = difflib.SequenceMatcher(None, stmt_lower, sentence.lower(), autojunk=False)
        if matcher.quick_ratio() < 0.6:
            continue  # upper bound on ratio() -- cheap, and usually decisive
        if matcher.ratio() >= 0.6:
            return True
    return False


def is_substantive_finding(statement: str) -> bool:
    """True when `statement` is a real staff finding rather than a bare token.

    Staff findings (unlike Sunshine Ledger's own effects) are attributed to
    legislative staff, so they don't need conditional wording -- a plain
    "The bill will have a significant, negative fiscal impact ..." is a real
    finding worth keeping. What isn't worth keeping is a template artifact
    like a bare "None." or "Indeterminate." left over from a fiscal
    statement's category list. A finding counts as substantive when it has
    at least 4 words and isn't just one of those bare tokens.
    """
    if not statement:
        return False
    text = normalize_ws(statement)
    if not text:
        return False
    if len(text.split()) < 4:
        return False
    if text.rstrip(".").strip().lower() in _BARE_FINDING_TOKENS:
        return False
    return True


def fiscal_option_kind(statement: str) -> str | None:
    """Which "None / Indeterminate / Insignificant" option a staff finding
    reports, or None for a real finding that isn't just a category status."""
    if not statement or _SIGNIFICANT.search(statement):
        return None
    for kind, pattern in _OPTION_KINDS:
        if pattern.search(statement):
            return kind
    return None


def _between(text: str, patterns: list[tuple[str, str]]) -> str | None:
    for start, end in patterns:
        m = re.search(start, text, re.MULTILINE)
        if not m:
            continue
        rest = text[m.end():]
        e = re.search(end, rest, re.MULTILINE)
        body = rest[: e.start()] if e else rest
        body = _NAV_LINE.sub("", body).strip()
        if body:
            return body
    return None


def extract_effect_section(analysis_text: str) -> str | None:
    """Staff's section-by-section account of what the bill changes."""
    return _between(analysis_text, _EFFECT_PATTERNS)


def extract_fiscal_section(analysis_text: str) -> str | None:
    """Staff's fiscal impact statement (state, local, private sector)."""
    return _between(analysis_text, _FISCAL_PATTERNS)
