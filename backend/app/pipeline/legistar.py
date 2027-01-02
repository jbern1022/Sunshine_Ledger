"""Legistar ingestion for city legislation
(Roadmap Step 7: local bills, confirmed Legistar-platform cities only).

Legistar exposes a public read API per client at
https://webapi.legistar.com/v1/{client}/... with no auth required for read
access (BRD 9 assumption).

Adding a Legistar city is one entry in CLIENT_JURISDICTIONS: the nightly
run (`python -m app.pipeline.legistar --nightly`), the data-freshness
registry and the per-city counts all read from it. A client's `level` is
"city" (the default) or "county" (e.g. Broward County); it sets the stored
jurisdiction_level and geo_scope_type.
"""

from __future__ import annotations

import html
import logging
import re
from datetime import date, datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Bill, Entity, Relationship, Source
from app.pipeline._retry import with_retry
from app.pipeline._status import normalize_status
from app.pipeline._text_limits import CHAMBER_MAX_LENGTH, fit
from app.pipeline.item_kind import item_kind
from app.pipeline.source_checks import record_check
from app.pipeline.topic_tagging_ollama import tag_local_bill
from app.pipeline.sources import add_or_reuse_source, text_digest

logger = logging.getLogger(__name__)

LEGISTAR_BASE_URL = "https://webapi.legistar.com/v1/{client}"

# Legistar client tokens confirmed against the live API (not guessable from
# city name -- e.g. Miami's is "miamifl", not "miami"; Jacksonville's is
# "jaxcityc", not "jacksonville"). Also doubles as the public site subdomain
# (https://{client}.legistar.com).
#
# `nightly` marks the clients the nightly job ingests. Miami stays False: its
# Legistar client holds ~6 legacy records and the real data is scraped from
# iQM2 (miami_iqm2.py). `label` and `note` feed the data-freshness registry
# (app/api/sources.py).
CLIENT_JURISDICTIONS = {
    "miamifl": {"jurisdiction": "Miami", "county": "Miami-Dade County", "nightly": False},
    "jaxcityc": {
        "jurisdiction": "Jacksonville",
        "county": "Duval County",
        "nightly": True,
        "label": "Jacksonville City Council (Legistar)",
        "note": "The most recent council matters. Matters without a PDF attachment have no full text.",
    },
    # County commission, live Legistar (2 bodies; newest matter 2026-10-12). Its
    # types are agenda categories ("Consent Item", "Regular Item") and nearly
    # every title is "MOTION TO ...", so the kind of record comes from the title
    # (see derived_item_type). No sponsors are listed on its matters.
    "broward": {
        "jurisdiction": "Broward County",
        "county": "Broward County",
        "level": "county",
        "publisher": "Broward County Commission (Legistar)",
        "item_type_from_title": True,
        # Exhibit names vary ("Exhibit 2 - Proposed Ordinance", "Exhibit 1 -
        # Resolution to Publish Notice ..."); the proposed form is preferred.
        "text_attachment": [
            r"^\s*exhibit\s*\d+\s*[-\u2013\u2014]\s*proposed\s+(ordinance|resolution)",
            r"^\s*exhibit\s*\d+\s*[-\u2013\u2014]\s*(ordinance|resolution)\b",
        ],
        "nightly": True,
        "label": "Broward County Commission (Legistar)",
        "note": "The most recent county commission matters. Most are motions; the record is labelled "
        "legislation only when the motion adopts a resolution or enacts an ordinance. "
        "Matters without a PDF attachment have no full text.",
    },
    # Hernando and DeSoto counties: sampled 2026-10-27 (200 newest matters each,
    # newest 2026-10-26, no sponsors on the matters checked). Their own types
    # ("Resolution", "Ordinance", "Agenda Item", "Presentation", ...) already map to
    # kinds. The instrument is the attachment named just "Resolution" / "Ordinance"
    # (optionally with its number); "Budget Resolution" and exhibits are not it.
    "hernandocountyfl": {
        "jurisdiction": "Hernando County",
        "county": "Hernando County",
        "level": "county",
        "publisher": "Hernando County Board of County Commissioners (Legistar)",
        "nightly": True,
        "label": "Hernando County Commission (Legistar)",
        "note": "The most recent county commission matters. About half are resolutions and ordinances; "
        "the rest are agenda items, presentations and correspondence. Matters without a PDF attachment have no full text.",
        "text_attachment": [r"^\s*(resolution|ordinance)\s*$", r"^\s*(resolution|ordinance)\s+[\w-]+\s*$"],
    },
    "desotobocc": {
        "jurisdiction": "DeSoto County",
        "county": "DeSoto County",
        "level": "county",
        "publisher": "DeSoto County Board of County Commissioners (Legistar)",
        "nightly": True,
        "label": "DeSoto County Commission (Legistar)",
        "note": "The most recent county commission matters. About a quarter are resolutions and ordinances; "
        "many others are typed just \"Other\" (rezonings, agreements) and are not labelled legislation. "
        "Matters without a PDF attachment have no full text.",
        "text_attachment": [r"^\s*(resolution|ordinance)\s*$", r"^\s*(resolution|ordinance)\s+[\w-]+\s*$"],
    },
    # Six more county clients, sampled 2026-10-27 (200 newest matters each, all current).
    # Their own types are agenda categories ("Consent", "Public Hearing"), so
    # `instrument_from_title` reads the instrument from the title (titled_instrument).
    # No text_attachment pattern yet: the scan fallback picks the attachment until a
    # first ingest shows what each county names its instruments. First ingest by hand
    # and spot-check sponsors, kinds and text before relying on the nightly.
    "pinellas": {
        "jurisdiction": "Pinellas County",
        "county": "Pinellas County",
        "level": "county",
        "publisher": "Pinellas County Board of County Commissioners (Legistar)",
        "instrument_from_title": True,
        "nightly": True,
        "label": "Pinellas County Commission (Legistar)",
        "note": "The most recent county commission matters. Most are delegated items and contracts; the record is "
        "labelled legislation when the county types it a resolution or ordinance, or the title is one. "
        "Matters without a PDF attachment have no full text.",
    },
    "brevardfl": {
        "jurisdiction": "Brevard County",
        "county": "Brevard County",
        "level": "county",
        "publisher": "Brevard County Board of County Commissioners (Legistar)",
        "instrument_from_title": True,
        "nightly": True,
        "label": "Brevard County Commission (Legistar)",
        "note": "The most recent county commission matters. Most are public hearings and consent items; the record "
        "is labelled legislation when its title is a resolution or ordinance or approves one. "
        "Matters without a PDF attachment have no full text.",
    },
    "marionfl": {
        "jurisdiction": "Marion County",
        "county": "Marion County",
        "level": "county",
        "publisher": "Marion County Board of County Commissioners (Legistar)",
        "instrument_from_title": True,
        "nightly": True,
        "label": "Marion County Commission (Legistar)",
        "note": "The most recent county commission matters. Most are consent items and requests; the record is "
        "labelled legislation when the request is to adopt or approve a resolution or ordinance. "
        "Matters without a PDF attachment have no full text.",
    },
    "martin": {
        "jurisdiction": "Martin County",
        "county": "Martin County",
        "level": "county",
        "publisher": "Martin County Board of County Commissioners (Legistar)",
        "instrument_from_title": True,
        "nightly": True,
        "label": "Martin County Commission (Legistar)",
        "note": "The most recent county commission matters. Most are consent and departmental items; the record is "
        "labelled legislation when its title adopts or considers a resolution or ordinance. "
        "Matters without a PDF attachment have no full text.",
    },
    "polkcountyfl": {
        "jurisdiction": "Polk County",
        "county": "Polk County",
        "level": "county",
        "publisher": "Polk County Board of County Commissioners (Legistar)",
        "instrument_from_title": True,
        "nightly": True,
        "label": "Polk County Commission (Legistar)",
        "note": "The most recent county commission matters. Most are consent agenda items; the record is labelled "
        "legislation when its title adopts or sets a hearing on a resolution or ordinance. "
        "Matters without a PDF attachment have no full text.",
    },
    "seminolecountyfl": {
        "jurisdiction": "Seminole County",
        "county": "Seminole County",
        "level": "county",
        "publisher": "Seminole County Board of County Commissioners (Legistar)",
        "instrument_from_title": True,
        "nightly": True,
        "label": "Seminole County Commission (Legistar)",
        "note": "The most recent county commission matters. Most are consent items and variances; the record is "
        "labelled legislation when the Chairman is asked to execute, or the Board to adopt, a resolution or ordinance. "
        "Matters without a PDF attachment have no full text.",
    },
    # Orange County: the Comptroller hosts the county's Legistar (token not guessable).
    # Agenda PDFs live on apps.ocfl.net; 200 newest sampled 2026-10-27, newest 2026-10-26.
    "occompt": {
        "jurisdiction": "Orange County",
        "county": "Orange County",
        "level": "county",
        "publisher": "Orange County Board of County Commissioners (Legistar, hosted by the Comptroller)",
        "instrument_from_title": True,
        "nightly": True,
        "label": "Orange County Commission (Legistar)",
        "note": "The most recent county commission matters. Most are recommendations, public hearings and "
        "contracts; the record is labelled legislation when its title is a resolution or ordinance or approves one. "
        "Land-use ordinances titled only by the amendment they make are not labelled. "
        "Matters without a PDF attachment have no full text.",
    },
    # Coral Gables, Key West, Delray Beach: sampled 2026-10-13 (200 newest
    # matters, sponsors on 12, attachments on 5 ordinances/resolutions each).
    "coralgables": {
        "jurisdiction": "Coral Gables",
        "county": "Miami-Dade County",
        "nightly": True,
        "label": "Coral Gables City Commission (Legistar)",
        "note": "The most recent commission matters. Matters without a PDF attachment have no full text.",
        # "R-2025-465 Signed" (the adopted resolution), "Draft Ordinance".
        "text_attachment": [r"^\s*r-\d{4}-\d+", r"draft\s+ordinance", r"^\s*\d{4}\s+.*resolution\b"],
    },
    "keywest": {
        "jurisdiction": "Key West",
        "county": "Monroe County",
        "nightly": True,
        "label": "Key West City Commission (Legistar)",
        "note": "The most recent commission matters. Matters without a PDF attachment have no full text.",
        # The attachment is simply named "Resolution" / "Resolution 24-137".
        "text_attachment": [r"^\s*resolution\s*$", r"^\s*(resolution|ordinance)\s+\d", r"^\s*ordinance\s*$"],
    },
    "delraybeach": {
        "jurisdiction": "Delray Beach",
        "county": "Palm Beach County",
        "nightly": True,
        # Sponsors are city departments ("Development Services Department"), not people.
        "body_sponsors_as_committees": True,
        "label": "Delray Beach City Commission (Legistar)",
        "note": "The most recent commission matters. Many are development requests, which are labelled "
        "as such rather than as legislation. Matters without a PDF attachment have no full text.",
        # "Ordinance No. 40-26" (anchored: "Legal Review, Ordinance No. 40-26" is not it).
        "text_attachment": [r"^\s*(ordinance|resolution)\s+no\.", r"^\s*resolution\b"],
    },
    # Hollywood and Clearwater: sampled 2026-10-13 (200 newest matters each, no
    # sponsors). Hollywood's own types ("Resolution", "Ordinance", "Planning - PDB",
    # "Presentation") already map to the right kinds. Clearwater types 166 of 200
    # as "Action Item", so those read the kind from the title.
    "hollywoodfl": {
        "jurisdiction": "Hollywood",
        "county": "Broward County",
        "nightly": True,
        "label": "Hollywood City Commission (Legistar)",
        "note": "The most recent commission matters. Planning board items, presentations and proclamations "
        "are labelled as such rather than as legislation. Matters without a PDF attachment have no full text.",
        # "Ordinance", "Resolution - Settlement of ...", "Reso - CRA Meeting Time Change",
        # "1 - FY27 Gen Fund SS Grants Resolution". Not "Business Impact Statement for Ordinance ...".
        "text_attachment": [r"^\s*(ordinance|resolution)\b", r"^\s*reso\b", r"\bresolution\b"],
    },
    "clearwater": {
        "jurisdiction": "Clearwater",
        "county": "Pinellas County",
        "nightly": True,
        "adopted_instrument_from_title": ["Action Item"],
        "label": "Clearwater City Council (Legistar)",
        "note": "The most recent council matters. Most are agenda actions (contracts, code-enforcement cases, "
        "presentations); an item is labelled legislation only when it adopts an ordinance or resolution. "
        "Matters without a PDF attachment have no full text.",
        # "9937-26_Operating_Ordinance_27", "Ordinance_9939-26.pdf", "26-09-01_Ordinance 9889-26.docx",
        # then "Resolution 26-17", "MILLAGE RESOLUTION-26-01.pdf". Exhibits carry neither word.
        "text_attachment": [r"(?<![a-z])ordinance", r"resolution[\s_-]*\d{2}-\d+"],
    },
    # Miramar, Doral, Hallandale Beach, Coconut Creek, Pinecrest: sampled 2026-10-15
    # (200 newest matters each). Their own types (Resolution / Ordinance / Discussion /
    # Presentation / Minutes ...) already map to the right kinds; only the attachment
    # that is the instrument itself needed a pattern.
    "miramar": {
        "jurisdiction": "Miramar",
        "county": "Broward County",
        "nightly": True,
        "label": "Miramar City Commission (Legistar)",
        "note": "The most recent commission matters. Matters without a PDF attachment have no full text.",
        # "O1871 2nd Reading Millage" (the adopted reading, preferred), "TO1867 FIRST READING ...",
        # "R8832 Fire Station 84 ...", "TR8835 ...", "TR#8816 - ...".
        "text_attachment": [
            r"^\s*t?o\s?#?\d{3,}.*(2nd|second)\s+reading",
            r"^\s*t?[or]\s?#?\d{3,}",
        ],
    },
    "doral": {
        "jurisdiction": "Doral",
        "county": "Miami-Dade County",
        "nightly": True,
        # Sponsors mix council members and bodies ("Planning and Zoning").
        "body_sponsors_as_committees": True,
        "label": "Doral City Council (Legistar)",
        "note": "The most recent council matters. Matters without a PDF attachment have no full text.",
        # "Ord. No. 2026-26 Amendment to Micromobility Devices", "Res. No. 26-Special Event Permit ...".
        "text_attachment": [r"^\s*(res|ord)\.?\s*no\.?"],
    },
    "hallandalebeach": {
        "jurisdiction": "Hallandale Beach",
        "county": "Broward County",
        "nightly": True,
        "label": "Hallandale Beach City Commission (Legistar)",
        "note": "The most recent commission matters. Matters without a PDF attachment have no full text.",
        # "Exhibit 1 - Ordinance" / "Exhibit 1 \u2013 Resolution" (hyphen or en dash).
        "text_attachment": [r"^\s*exhibit\s*1\s*[-\u2013\u2014]\s*(ordinance|resolution)\s*$"],
    },
    "coconutcreek": {
        "jurisdiction": "Coconut Creek",
        "county": "Broward County",
        "nightly": True,
        # Sponsors are partly departments ("City Clerk", "Resilient Design and Development").
        "body_sponsors_as_committees": True,
        "label": "Coconut Creek City Commission (Legistar)",
        "note": "The most recent commission matters. Matters without a PDF attachment have no full text.",
        # "ORDINANCE 2026-045-Code Amdmt-... (2nd Reading)" and "RESOLUTION 2026-155-1-...", not "BACKUP-Resolution ...".
        "text_attachment": [r"^\s*(ordinance|resolution)\s+\d{4}-"],
    },
    "pinecrest": {
        "jurisdiction": "Pinecrest",
        "county": "Miami-Dade County",
        "nightly": True,
        "label": "Pinecrest Village Council (Legistar)",
        "note": "The most recent council matters. Matters without a PDF attachment have no full text.",
        # "TAB 7-Ordinance - First Reading - ...", "TAB 2-Consent - Resolution - Bid Award ...".
        "text_attachment": [r"^\s*tab\s*\d+\s*-\s*(consent\s*-\s*)?(resolutions?|ordinance)\b"],
    },
    "margatefl": {
        "jurisdiction": "Margate",
        "county": "Broward County",
        "nightly": True,
        "label": "Margate City Commission (Legistar)",
        "note": "The most recent commission matters, including Community Redevelopment Agency items. Matters without a PDF attachment have no full text.",
        # The instrument is the attachment named just "RESOLUTION" or "ORDINANCE"; the others are agreements, exhibits and backup.
        "text_attachment": [r"^\s*(resolution|ordinance)\s*$"],
    },
    "deltona": {
        "jurisdiction": "Deltona",
        "county": "Volusia County",
        "nightly": True,
        # Sponsors mix people with departments and boards ("Planning Department").
        "body_sponsors_as_committees": True,
        "label": "Deltona City Commission (Legistar)",
        "note": "The most recent commission matters. About half are code-enforcement cases, and some resolutions are filed "
        "under contract, report or discussion types, so they are not labelled legislation. "
        "Matters without a PDF attachment have no full text.",
        # "Resolution No. 2026-97", "Ordinance 19-2026", "Ordinance No. 16-2026_Live Local Update".
        "text_attachment": [r"^\s*(ordinance|resolution)\s+(no\.?\s*)?\d{1,4}-\d{2,4}"],
    },
    "cityofedgewater": {
        "jurisdiction": "Edgewater",
        "county": "Volusia County",
        "nightly": True,
        "label": "Edgewater City Council (Legistar)",
        "note": "The most recent council matters. Most are informational reports, consent awards and planning items. "
        "Matters without a PDF attachment have no full text.",
        # "2026-R-42 Budget Adjustments Final FY26 with Exhibit A", "2026-R-41 Veteran Organization of the Year".
        "text_attachment": [r"^\s*\d{4}-r-\d+"],
    },
    "cityofnorthport": {
        "jurisdiction": "North Port",
        "county": "Sarasota County",
        "nightly": True,
        "label": "North Port City Commission (Legistar)",
        "note": "The most recent commission matters. About three quarters are zoning and code hearing cases, which are not labelled "
        "legislation. Matters without a PDF attachment have no full text.",
        # "Ordinance - First Reading", "Resolution 2026-R-68"; the other attachments are staff reports and minutes.
        "text_attachment": [r"^\s*(ordinance|resolution)\b"],
    },
    "venice": {
        "jurisdiction": "Venice",
        "county": "Sarasota County",
        "nightly": True,
        "label": "Venice City Council (Legistar)",
        "note": "The most recent council matters. Many are agreements, recognitions and presentations, which are not labelled "
        "legislation. Matters without a PDF attachment have no full text.",
        # The instrument is the attachment named just "Ordinance" or "Resolution"; the others are memoranda and exhibits.
        "text_attachment": [r"^\s*(ordinance|resolution)\s*$"],
    },
    "plantcity": {
        "jurisdiction": "Plant City",
        "county": "Hillsborough County",
        "nightly": True,
        # Every sampled sponsor (3 of 3) is the clerk's login name, not a person.
        "ignore_sponsors": ["Granicus User"],
        # The city types nearly every agenda item "Resolution" (100 of 100 sampled
        # 2026-10-27, including "City Manager's Report" and approvals of minutes);
        # only items that cite a numbered resolution or ordinance count as legislation.
        "legislation_needs_numbered_instrument": True,
        "label": "Plant City Commission (Legistar)",
        "note": "The most recent commission matters. The city types almost every agenda item \"Resolution\", so an item is labelled "
        "legislation only when its title cites a numbered resolution or ordinance. The sampled legislation-typed matters had no "
        "attachments, so most have no full text.",
    },
    "wellington": {
        "jurisdiction": "Wellington",
        "county": "Palm Beach County",
        "nightly": True,
        # Resolutions and ordinances sit under many types ("Easement", "Discussion Item", "PZ-Zoning Text Amendment"),
        # so the kind comes from a title that starts "RESOLUTION NO. R2026-55" / "ORDINANCE NO. 2026-18".
        "numbered_instrument_from_title": True,
        "label": "Wellington Village Council (Legistar)",
        "note": "The most recent council matters. Many are presentations, purchasing items and code hearing cases; an item is labelled "
        "legislation when its own type says so or its title begins with a numbered resolution or ordinance. "
        "Matters without a PDF attachment have no full text.",
        # "1. Resolution No. R2026-55- ...", "1. Ordinance 2026-20 CPA", "Ord 2026-18- ..."; exhibits are skipped.
        "text_attachment": [r"^\s*(?:\d+\.\s*)?(?:ord(?:inance)?|resolution)\b(?!.*exhibit)"],
    },
    "marcoisland": {
        "jurisdiction": "Marco Island",
        "county": "Collier County",
        "nightly": True,
        "label": "Marco Island City Council (Legistar)",
        "note": "The most recent council matters. About a third are code enforcement cases and many are staff reports and updates, "
        "which are not labelled legislation. Matters without a PDF attachment have no full text.",
        # "RESOLUTION 26-70"; most other attachments are staff reports, not the instrument.
        "text_attachment": [r"^\s*(ordinance|resolution)\s+\d"],
    },
    "ocala": {
        "jurisdiction": "Ocala",
        "county": "Marion County",
        "nightly": True,
        # Ordinances, resolutions and budget resolutions carry their own types
        # (13, 6 and 12 of the 300 newest matters, 2026-10-29), so no title rule is
        # needed. The rest is "Agenda Item", code cases and magistrate cases.
        "label": "Ocala City Council (Legistar)",
        "note": "The most recent council matters. About a third are code-enforcement and special-magistrate cases and most of the rest "
        "are agenda items, which are not labelled legislation. Ordinance attachments are plan maps and staff reports, not the "
        "instrument, so ordinances have no full text.",
    },
    "pinellaspark": {
        "jurisdiction": "Pinellas Park",
        "county": "Pinellas County",
        "nightly": True,
        # Sponsors are departments ("Community Development", "Police", "City Clerk").
        "body_sponsors_as_committees": True,
        # Most items are typed "Other"; the instruments among them open "ORDINANCE NO. 2026-26." / "RESOLUTION NO. 2026-14.".
        "numbered_instrument_from_title": True,
        "label": "Pinellas Park City Council (Legistar)",
        "note": "The most recent council matters. Most are typed \"Other\" by the city; an item is labelled legislation when its own type "
        "says so or its title begins with a numbered resolution or ordinance. Matters without a PDF attachment have no full text.",
    },
    "fortlauderdale": {
        "jurisdiction": "Fort Lauderdale",
        "county": "Broward County",
        "nightly": True,
        # Every sampled sponsor (25 of 25, 2026-10-13) is a meeting body such as
        # "City Commission Regular Meeting", never a person: store them as
        # committees so they stay out of the legislator lists.
        "body_sponsors_as_committees": True,
        # Attachment names that are the legislation itself, best first: the
        # adopted instrument ("ORDINANCE NO. C-26-40", "RESOLUTION NO. 26-84"),
        # then the proposed form ("Exhibit 4 - Resolution"). Not the
        # "Commission Agenda Memo", which is staff commentary.
        "text_attachment": [
            r"^\s*(ordinance|resolution)\s+no\.",
            r"^\s*exhibit\s*\d+\s*[-\u2013\u2014]\s*(ordinance|resolution)\s*$",
        ],
        "label": "Fort Lauderdale City Commission (Legistar)",
        "note": "The most recent commission matters. Matters without a PDF attachment have no full text.",
    },
}


# "MOTION TO ENACT Ordinance, ...", "MOTION TO ADOPT Resolution ...": the motion
# itself adopts the instrument. "MOTION TO DIRECT ... to draft an Ordinance" only
# asks for one to be written, so the verb is part of the rule.
_ADOPTS_LEGISLATION = re.compile(
    r"^\W*(?:a\.?\s+)?motion to (?:adopt|enact|approve|pass|amend)\b[^.\n]{0,60}?\b(ordinance|resolution)\b",
    re.IGNORECASE,
)


def derived_item_type(title: str) -> str:
    """Kind of record for a client whose own types are agenda categories.

    Broward's types are "Consent Item" / "Regular Item" and its titles are
    nearly all "MOTION TO ...". A motion that adopts a resolution or enacts an
    ordinance says so right after the verb, so those read as legislation;
    every other motion (including a direction to draft one) stays a motion.
    A heuristic, checked against Broward's 300 newest titles on 2026-10-13
    (82 legislation, none missed against a looser rule).
    """
    match = _ADOPTS_LEGISLATION.search(" ".join((title or "").split()))
    if match:
        return "Ordinance" if match.group(1).lower() == "ordinance" else "Resolution"
    return "Motion"


# "Adopt Ordinance 9931-26 on second reading", "... and adopt Resolution 26-02".
_ADOPTS_INSTRUMENT = re.compile(r"\badopt(?:ing)?\s+(?:the\s+)?(?:[\w-]+\s+){0,3}?(ordinance|resolution)\b", re.IGNORECASE)

# Titles that stand in for a title: the clerk's template text, never a real name.
_PLACEHOLDER_TITLE = re.compile(r"^\W*(?:enter\s+(?:title|text)(?:\s+here)?|title\s+to\s+come|tbd|n/?a)\W*$", re.IGNORECASE)


def adopted_instrument(title: str) -> str | None:
    """"Ordinance" or "Resolution" when an agenda action's title says it adopts
    one, else None. For clients (Clearwater) that type most items "Action Item"."""
    match = _ADOPTS_INSTRUMENT.search(" ".join((title or "").split()))
    return match.group(1).capitalize() if match else None


# "RESOLUTION NO. R2026-55 (FPL NON-EXCLUSIVE EASEMENT ...)", "ORDINANCE NO. 2026-18 (...)", "Resolution #225-2026 ...".
_NUMBERED_INSTRUMENT = re.compile(r"^\s*(ordinance|resolution)\s+(?:no\.?\s*)?#?\s*[A-Za-z]{0,2}\d", re.IGNORECASE)


def numbered_instrument(title: str) -> str | None:
    """"Ordinance" or "Resolution" when a title opens with a numbered one, else None.
    For clients (Wellington) whose own types are agenda or zoning categories."""
    match = _NUMBERED_INSTRUMENT.search(" ".join((title or "").split()))
    return match.group(1).capitalize() if match else None


# "Resolution #229-2026 approving ...", "Public hearing on ordinance # 18-2026 to annex ...".
_CITES_NUMBERED_INSTRUMENT = re.compile(r"\b(?:ordinance|resolution)\s+(?:no\.?\s*)?#?\s*[A-Za-z]{0,2}\d", re.IGNORECASE)


def cites_numbered_instrument(title: str) -> bool:
    """True when a title names a numbered resolution or ordinance anywhere in it.
    For a client (Plant City) that types every agenda item "Resolution": reports,
    minutes and presentations carry the type too, but only real instruments cite
    a number."""
    return bool(_CITES_NUMBERED_INSTRUMENT.search(" ".join((title or "").split())))


# County agendas type most items by agenda category ("Consent", "Public Hearing"),
# so the title is the only place the instrument shows. Either the title opens with
# it ("Resolution recognizing ...", "An Ordinance Amending ...") or an approval verb
# is followed within a few words by it ("Approve and authorize the Chairman to
# execute a Resolution ...", "SET HEARING ... to consider the adoption of an
# ordinance ..."). Precision over recall: a title that only mentions one in a later
# clause, or is long and compound, stays as the source's own type.
_TITLED_LEAD = re.compile(r"^\W*(?:[a-z]\.\s+)?(?:an?\s+|the\s+)?(?:proposed\s+)?(ordinance|resolution)s?\b", re.IGNORECASE)
_TITLED_VERB = re.compile(
    r"\b(?:approv(?:e|al|ing)|adopt(?:ion|ing)?|enact(?:ment|ing)?|execut(?:e|ion)|consider(?:ation|ing)?)\b"
    r"(?:\s+and\s+\w+)?(?:[\s,]+(?:the|an?|of|to)){0,3}(?:[\s,]+[\w'\u2019-]+){0,3}?[\s,]+(ordinance|resolution)s?\b",
    re.IGNORECASE,
)
_NOT_AN_INSTRUMENT = re.compile(r"\b(?:dispute|conflict|alternative)\s+resolution\b", re.IGNORECASE)
MAX_TITLED_VERB_CHARS = 300


def titled_instrument(title: str) -> str | None:
    """"Ordinance" or "Resolution" when a title is the instrument or its approval, else None."""
    text = _NOT_AN_INSTRUMENT.sub(" ", " ".join((title or "").split()))
    match = _TITLED_LEAD.search(text)
    if not match and len(text) <= MAX_TITLED_VERB_CHARS:
        match = _TITLED_VERB.search(text)
    return match.group(match.lastindex).capitalize() if match else None


def is_placeholder_title(text: str | None) -> bool:
    return bool(text) and bool(_PLACEHOLDER_TITLE.match(" ".join(text.split())))


def client_level(client_name: str) -> str:
    return CLIENT_JURISDICTIONS[client_name].get("level", "city")


def source_key(client_name: str) -> str:
    """The source_checks / data-freshness key for one Legistar client."""
    return f"legistar_{client_name}"


def nightly_clients() -> list[str]:
    return [name for name, info in CLIENT_JURISDICTIONS.items() if info.get("nightly")]


class LegistarClient:
    def __init__(self, client_name: str) -> None:
        self.client_name = client_name
        self._client = httpx.Client(base_url=LEGISTAR_BASE_URL.format(client=client_name), timeout=30.0)

    def get_matters(self, *, top: int = 50) -> list[dict]:
        """Recent legislative matters (ordinances, resolutions), newest first."""

        def _do_request() -> list[dict]:
            resp = self._client.get(
                "/Matters",
                params={"$orderby": "MatterIntroDate desc", "$top": str(top)},
            )
            resp.raise_for_status()
            return resp.json()

        return with_retry(_do_request, description=f"Legistar[{self.client_name}] get_matters")

    def get_sponsors(self, matter_id: int) -> list[dict]:
        def _do_request() -> list[dict]:
            resp = self._client.get(f"/Matters/{matter_id}/Sponsors")
            resp.raise_for_status()
            return resp.json()

        return with_retry(_do_request, description=f"Legistar[{self.client_name}] get_sponsors({matter_id})")


def _bill_title(matter: dict) -> str:
    """MatterName is null in practice for both confirmed clients -- MatterTitle
    carries the actual legislative title (full legal text, sometimes several
    paragraphs). entities.name is capped at 500 chars, so truncate here; the
    full text is kept in bill.description instead.

    A version of exactly this kind of untruncated-field bug (a different
    column, same root cause) crashed nightly ingestion for four consecutive
    nights in August 2026 -- see docs/RUNBOOK.md's "Steps are deliberately
    isolated" note. This function exists so the truncation rule has a name
    and can be tested on its own."""
    # Legistar titles carry HTML entities ("G&amp;B Oyster Bar"); the site
    # escapes text itself, so an undecoded entity would show literally.
    candidates = [t for t in (matter.get("MatterName"), matter.get("MatterTitle")) if t and not is_placeholder_title(t)]
    full_title = _tidy_title(html.unescape(candidates[0])) if candidates else f"Matter {matter['MatterId']}"
    return full_title if len(full_title) <= 490 else full_title[:489] + "…"


# Jacksonville puts the matter's latest history entry in its title, on a line of its
# own: "10/27/26 CO Introduced: R" or "10/27/26 CO Introduced: LUZ, JWC". It is not
# part of the title; the hearing-schedule lines that may follow it are, and stay.
_HISTORY_LINE = re.compile(r"^\s*\d{1,2}/\d{1,2}/\d{2,4}\s+[A-Z]{1,4}\s+[A-Za-z][A-Za-z ]*:.*$")


def _tidy_title(title: str) -> str:
    """Drop history-entry lines and flatten line breaks to single spaces (browsers
    already show them that way; plain-text uses such as feeds and page titles do
    not). The original text stays in bill.description."""
    lines = [ln for ln in re.split(r"\r\n|\r|\n", title) if not _HISTORY_LINE.match(ln)]
    return " ".join(" ".join(lines).split())


def _bill_number(matter: dict) -> str:
    """The clerk's file number. Hollywood's planning-board items carry
    "MatterFile": null (a present-but-null key, so dict.get's default does not
    apply), which violated bills.bill_number NOT NULL on the 2026-10-16 seed run."""
    return matter.get("MatterFile") or str(matter["MatterId"])


def _bill_session(matter: dict) -> str:
    """Legistar has no real 'session' concept (that's a state-legislature
    idea) -- we derive a year label from the agenda date so bills group
    sensibly, falling back to "current" when the date is missing or doesn't
    start with a parseable year."""
    year = str(matter.get("MatterAgendaDate", ""))[:4]
    return year if year.isdigit() else "current"


def _get_or_create_bill_entity(db: Session, *, client_name: str, matter_id: int) -> Entity | None:
    return db.execute(
        select(Entity).where(
            Entity.entity_type == "bill",
            Entity.external_ids["legistar_matter_id"].as_string() == str(matter_id),
            Entity.external_ids["legistar_client"].as_string() == client_name,
        )
    ).scalar_one_or_none()


def _get_or_create_person(
    db: Session, *, name: str, client_name: str, jurisdiction: str, committee: bool = False
) -> Entity:
    existing = db.execute(
        select(Entity).where(
            Entity.entity_type == "person",
            Entity.name == name,
            Entity.jurisdiction_name == jurisdiction,
        )
    ).scalars().first()
    if existing:
        if committee and not (existing.attributes or {}).get("committee"):
            existing.attributes = {**(existing.attributes or {}), "committee": True}
        return existing

    person = Entity(
        entity_type="person",
        name=name,
        jurisdiction_level=client_level(client_name),
        jurisdiction_name=jurisdiction,
        external_ids={"legistar_client": client_name},
        attributes={"committee": True} if committee else {},
    )
    db.add(person)
    db.flush()
    return person


def ingest_local_bills(db: Session, *, client_name: str, limit: int = 50) -> list[Entity]:
    """Pull recent Matters for one Legistar client and upsert bill Entities."""
    if client_name not in CLIENT_JURISDICTIONS:
        raise ValueError(f"Unsupported Legistar client '{client_name}'; MVP supports {list(CLIENT_JURISDICTIONS)}")

    info = CLIENT_JURISDICTIONS[client_name]
    jurisdiction = info["jurisdiction"]
    client = LegistarClient(client_name)
    matters = client.get_matters(top=limit)

    written: list[Entity] = []
    now = datetime.now(timezone.utc)

    for matter in matters:
        matter_id = matter["MatterId"]
        if all(is_placeholder_title(t) for t in (matter.get("MatterName"), matter.get("MatterTitle")) if t) and (
            matter.get("MatterName") or matter.get("MatterTitle")
        ):
            logger.info("Skipping Legistar matter %s (%s): placeholder title", matter_id, client_name)
            continue
        detail_url = f"https://{client_name}.legistar.com/LegislationDetail.aspx?ID={matter_id}"

        title = _bill_title(matter)

        entity = _get_or_create_bill_entity(db, client_name=client_name, matter_id=matter_id)
        if entity is None:
            entity = Entity(entity_type="bill", name=title, external_ids={})
            db.add(entity)

        entity.name = title
        entity.jurisdiction_level = client_level(client_name)
        entity.jurisdiction_name = jurisdiction
        entity.external_ids = {
            **entity.external_ids,
            "legistar_matter_id": str(matter_id),
            "legistar_client": client_name,
        }
        if info.get("item_type_from_title"):
            # source_item_type marks the type as derived, so item_kind --backfill
            # (which copies the source's own type) leaves it alone.
            entity.attributes = {
                **(entity.attributes or {}),
                "item_type": derived_item_type(title),
                "source_item_type": matter.get("MatterTypeName"),
            }
        elif matter.get("MatterTypeName") in info.get("adopted_instrument_from_title", ()) and adopted_instrument(title):
            # Only the items whose title adopts an instrument; the rest keep the
            # source's own type ("Action Item") like every other client.
            entity.attributes = {
                **(entity.attributes or {}),
                "item_type": adopted_instrument(title),
                "source_item_type": matter["MatterTypeName"],
            }
        elif (
            info.get("numbered_instrument_from_title")
            and item_kind(matter.get("MatterTypeName")) != "legislation"
            and numbered_instrument(title)
        ):
            # The client's own type is a category; the title says what the record is.
            entity.attributes = {
                **(entity.attributes or {}),
                "item_type": numbered_instrument(title),
                "source_item_type": matter.get("MatterTypeName"),
            }
        elif (
            info.get("legislation_needs_numbered_instrument")
            and matter.get("MatterTypeName")
            and item_kind(matter["MatterTypeName"]) == "legislation"
            and not cites_numbered_instrument(title)
        ):
            # The city types every agenda item "Resolution"; one that cites no numbered
            # instrument (a report, minutes) isn't legislation.
            entity.attributes = {
                **(entity.attributes or {}),
                "item_type": "Other",
                "source_item_type": matter["MatterTypeName"],
            }
        elif (
            info.get("instrument_from_title")
            and item_kind(matter.get("MatterTypeName")) != "legislation"
            and titled_instrument(title)
        ):
            entity.attributes = {
                **(entity.attributes or {}),
                "item_type": titled_instrument(title),
                "source_item_type": matter.get("MatterTypeName"),
            }
        elif matter.get("MatterTypeName"):
            entity.attributes = {**(entity.attributes or {}), "item_type": matter["MatterTypeName"]}  # see item_kind.py
        db.flush()

        source = Source(
            url=detail_url,
            document_reference=_bill_number(matter),
            publisher=info.get("publisher") or f"{jurisdiction} City Clerk (Legistar)",
            source_type="legistar_agenda",
            retrieved_at=now,
            metadata_json={"matter_id": matter_id, "matter_type": matter.get("MatterTypeName"),
                           "content_sha256": text_digest(matter)},
        )
        source = add_or_reuse_source(db, source)

        bill = entity.bill
        if bill is None:
            bill = Bill(entity_id=entity.id, bill_number=_bill_number(matter), session="")
            db.add(bill)

        bill.bill_number = _bill_number(matter)
        bill.session = _bill_session(matter)
        bill.chamber = fit(matter.get("MatterBodyName"), CHAMBER_MAX_LENGTH)
        bill.status = normalize_status(matter.get("MatterStatusName")) or "Introduced"
        bill.introduced_date = _parse_date(matter.get("MatterIntroDate"))
        bill.last_action_date = _parse_date(matter.get("MatterPassedDate")) or bill.introduced_date
        bill.last_action = matter.get("MatterStatusName")
        bill.full_text_url = detail_url
        bill.source_system = "legistar"
        bill.description = html.unescape(matter["MatterTitle"]) if matter.get("MatterTitle") else None
        bill.geo_scope_type = client_level(client_name)
        bill.geo_scope_names = [info["county"]]
        db.flush()

        try:
            for sponsor in client.get_sponsors(matter_id):
                name = sponsor.get("MatterSponsorName")
                if not name or name in info.get("ignore_sponsors", ()):
                    continue
                is_body = bool(sponsor.get("MatterSponsorBodyId")) and not sponsor.get("MatterSponsorNameId")
                person = _get_or_create_person(
                    db,
                    name=name,
                    client_name=client_name,
                    jurisdiction=jurisdiction,
                    committee=is_body and bool(info.get("body_sponsors_as_committees")),
                )
                exists = db.execute(
                    select(Relationship).where(
                        Relationship.from_entity_id == person.id,
                        Relationship.to_entity_id == entity.id,
                        Relationship.relationship_type == "sponsor",
                    )
                ).scalars().first()  # not scalar_one_or_none: a duplicated row once stopped Key West nightly (2026-10-14)
                if not exists:
                    db.add(
                        Relationship(
                            from_entity_id=person.id,
                            to_entity_id=entity.id,
                            relationship_type="sponsor",
                            source_id=source.id,
                        )
                    )
        except httpx.HTTPStatusError:
            logger.warning("No sponsor data for matter %s (%s)", matter_id, client_name)

        tag_local_bill(db, entity.id, title=title, description=bill.description or "")

        written.append(entity)

    db.commit()
    logger.info("Ingested %d local matters from Legistar client=%s", len(written), client_name)
    record_check(db, source_key(client_name), f"{len(written)} matters upserted")
    return written


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


if __name__ == "__main__":
    import argparse

    from app.db import SessionLocal

    parser = argparse.ArgumentParser(description="Ingest recent Legistar matters.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--nightly", action="store_true", help="every client marked nightly in CLIENT_JURISDICTIONS")
    group.add_argument("--client", help="one client token, e.g. fortlauderdale")
    parser.add_argument("--limit", type=int, default=200)
    args = parser.parse_args()

    clients = nightly_clients() if args.nightly else [args.client]
    failed = []
    for name in clients:
        session = SessionLocal()
        try:
            written = ingest_local_bills(session, client_name=name, limit=args.limit)
            print(f"Legistar ({name}): {len(written)} bills upserted")
        except Exception as exc:  # one city's outage must not stop the others
            logger.exception("Legistar ingest failed for %s", name)
            print(f"Legistar ({name}): FAILED: {exc}")
            failed.append(name)
        finally:
            session.close()
    raise SystemExit(1 if failed else 0)
