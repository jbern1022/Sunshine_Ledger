# Featured case: Florida HB 1389 (2026), "Affordable Housing"

**Draft v1, 2026-12-01. Not reviewed by a human.** Case object for the grant-ready featured demo
(Todoist `6hr2RCR6xGgCW42G` milestone step 2, `6j2GRvchJ474CF3G` W3, Gate 3 `6j2GVjcm4JXmg29p`). Written by Claude from the
site's stored record and the official documents, following the Accountability Case rules in the Data Model v1
("a bounded question, separate findings, no composite verdict"). Bill page: https://sunshineledger.josephbernal.com/bills/0b3edc73-ca8f-40df-9d98-d15e73b41da6.
The sentence-by-sentence audit of what the site says about this bill is in `CASE_HB1389_ERROR_LEDGER.md`.

## 1. The question

What did HB 1389 (2026) change in Florida law for local governments, how did the bill change between filing and
enactment, and what can be observed so far? This case does **not** ask whether the law is good or whether any
person deserves credit or blame.

* Jurisdiction: Florida (state). Instrument: House bill, 2026 Regular Session, enrolled as CS/CS/HB 1389.
* Period: 2026-01-09 (filed) to 2026-12-01 (this draft).
* Methodology: read the filed and enrolled texts; use the bill's own underline/strikethrough markings (kept in the
  stored text as `[added: ...]` / `[deleted: ...]`) to separate what the bill adds from existing law;
  quote only text that is verbatim in the enrolled bill; take votes and dates from the official history.
* Review state: draft, one reviewer (an AI assistant). No external or legal review. No corrections or disputes on file.

## 2. Documented roles

Only roles the record documents. The record has no attributable public statements by any sponsor about this bill
(`news` is empty), so **no credit or rhetoric claim is assessed**.

| Subject | Documented role | Source |
|---|---|---|
| Rep. Mike Redondo | Primary sponsor | LegiScan sponsor list (`/bills/0b3edc73-ca8f-40df-9d98-d15e73b41da6`) |
| Reps. Webster Barnaby, James Buchanan, Danny Nix | Co-sponsors | same |
| Commerce Committee; Housing, Agriculture & Tourism Subcommittee | Listed as committee sponsors; each reported the bill favorably with a committee substitute | same, House history |
| Florida Senate | Substituted the bill for SB 1548 and adopted delete-all amendment 668106 on 2026-03-06 | House/Senate history |

Not documented in the stored record: who offered Senate amendment 668106 or House amendment 680391. Stated as a
limitation, not inferred.

## 3. Path to law

| Date | Chamber | Event | Vote |
|---|---|---|---|
| 2026-01-09 | House | Filed (HB 1389, Rep. Mike Redondo, primary sponsor) |  |
| 2026-02-11 | House | Housing, Agriculture & Tourism Subcommittee: favorable with committee substitute (CS 1) | 15 yea, 0 nay, 2 absent |
| 2026-02-18 | House | Intergovernmental Affairs Subcommittee: favorable | 13 yea, 2 nay, 2 absent |
| 2026-02-24 | House | Commerce Committee: favorable with committee substitute (CS 2) | 18 yea, 5 nay, 3 absent |
| 2026-03-04 | House | Third reading: CS passed | 76 yea, 29 nay, 12 not voting |
| 2026-03-06 | Senate | Substituted for SB 1548; Senate amendment 668106 (delete-all) adopted; passed as amended | 34 yea, 0 nay, 5 absent |
| 2026-03-12 | House | House amendment 680391 to the Senate amendment adopted; House concurred and passed as amended | 98 yea, 4 nay, 15 not voting |
| 2026-03-13 | Senate | Concurred in the House amendment; passed | 35 yea, 0 nay, 3 not voting, 1 absent |
| 2026-03-13 | House | Ordered engrossed, then enrolled |  |
| 2026-06-15 | - | Signed by officers and presented to the Governor |  |
| 2026-06-26 | - | Approved by the Governor |  |
| 2026-06-29 | - | Chapter No. 2026-179 (companion SB 962 became Chapter No. 2026-163) |  |
| 2026-07-01 | - | Effective date (Section 13) |  |

Dates and counts are from the official history; each count equals the stored roll call
(`https://legiscan.com/FL/rollcall/H1389/...`, listed in `case-hb1389-sources.csv`). The three House committee amendments and two floor amendments are recorded as adopted;
the text of committee amendments 406455 and 789001 is not stored (limitation).

## 4. What was filed, and what became law

The enacted text is not a lightly amended version of the filed bill.

| | Filed (2026-01-09) | Enrolled (2026-03-16) |
|---|---|---|
| Length | 4 sections, 11,668 characters | 13 sections, 31,958 characters (with markings) |
| Parking requirements | 17 mentions; required counties and municipalities to eliminate parking requirements in certain cases | 0 mentions |
| Ad valorem exemption | amended s. 196.1979 (multifamily projects and accessory dwelling units) | amends s. 196.1978; no accessory-dwelling provisions |
| Height, setbacks, stepbacks | none | Sections 1 and 2 |
| Religious-institution and government-owned property | none | Sections 1 and 2 |
| Airport exception, fair-housing and sovereign immunity changes, density bonus, OPPAGA study | none | Sections 7 to 12 |

Source: word counts of the filed and enrolled bill text (`filed.pdf`, `enrolled.pdf`, fingerprints in section 8).

## 5. What the enacted law changes

Quotes are verbatim from the enrolled text. "Prior law" is derived from the bill's own markings: text with no
`[added]` marking is existing law that the bill leaves unchanged, and the Live Local Act text that the bill amends
(ss. 125.01055(7) and 166.04151(7)) already required local governments to allow multifamily use in
commercial, industrial and mixed-use areas with 40 percent affordability for 30 years. **This bill did not create that
requirement.**

| Section | What it does | Quote | Status vs prior law |
|---|---|---|---|
| 1, 2 | Counties and municipalities must authorize multifamily and mixed-use residential on government-owned property (the owner must be a party to the application) and on large religious-institution property | "A proposed development on property owned by a county, municipality, or school district must be within the geographic boundaries of the respective county, municipality, or school district, and the respective county, municipality, or school district must be a party to the application for the proposed development." | new |
| 1 | Counties may not restrict height through setbacks or stepbacks (municipalities: Section 2) | "A county may not restrict height below the height authorized under this paragraph through other dimensional means, such as establishing setbacks or stepbacks by height, or require setbacks or stepbacks that are more restrictive than the minimum permitted in the proposed development" | new |
| 1, 2 | Farms and farm operations are not 'commercial use' (and not 'industrial use') for these provisions | "Farms and farm operations as those terms are defined in s. 823.14(3) and uses associated therewith, including the packaging and sale of products raised on the premises, are not commercial use." | new |
| 1 | Assemblage of parcels (up to 15 feet apart) may not be excluded; sunsets July 1, 2030 | "This subparagraph expires July 1, 2030." | new |
| 3 | Retroactive to January 1, 2024 for the revised definitions | "The amendments made by this act to ss. 125.01055(7)(n) and 166.04151(7)(n), Florida Statutes, are intended to be remedial and clarifying in nature and apply retroactively to January 1, 2024." | new |
| 4 | Applicants who filed before July 1, 2026 may notify the local government by July 1, 2026 that they will proceed under the earlier provisions | "An applicant for a proposed development authorized under s. 125.01055(7), Florida Statutes, or s. 166.04151(7), Florida Statutes, who submitted an application, a written request, or a notice of intent to use such provisions to the county or municipality and which application, written request, or notice of intent has been received by the county or municipality, as applicable, before July 1, 2026, may notify the county or municipality by July 1, 2026, of its intent to proceed under the provisions of s. 125.01055(7), Florida Statutes, or s. 166.04151(7), Florida Statutes, as they existed at the time of submittal." | new |
| 5 | New definition of 'multifamily project' for the ad valorem exemption in s. 196.1978 | ""Multifamily project" shall include a development authorized under this subsection that is held under common ownership or control, approved and developed in compliance with the same site plan approval or development agreement or order, but shall exclude individual detached single-family residences, as well as parcels separated by more than 200 feet of land." | new |
| 6 | Section 5 changes first apply to the 2027 property tax roll | "The amendments made by this act to s. 196.1978, Florida Statutes, first apply to the 2027 property tax roll." | new |
| 7 | Airport exception: s. 125.01055(7) and s. 166.04151(7) do not apply near runways unless the airport governing body approves | "Sections 125.01055(7) and 166.04151(7) do not apply to any of the following, unless the respective application is approved by the governing body of the airport: (a) A proposed development near a runway within one- quarter of a mile laterally from the runway edge and within an area that is the width of one-quarter of a mile extending at right angles from the end of the runway for a distance of 10,000 feet of any existing airport runway or planned airport runway identified in the local government's airport master plan. (b) A proposed development within any airport noise zone identified in the federal land use compatibility table or in a land-use zoning or airport noise regulation adopted by the local government. (c) A proposed development that exceeds maximum height restrictions identified in the political subdivision's airport zoning regulation adopted pursuant to this section." | adds the airport-approval exception to existing runway exclusions |
| 9 | Land-use and permitting discrimination: adds religion and source of financing | "It is unlawful to discriminate in land use decisions or in the permitting of development based on race, color, national origin, sex, disability, familial status, or religion, or, except as otherwise provided by law, based on the source of financing of a development or proposed development, including, but not limited to, financing of a development or on a proposed development for housing that is affordable as defined in s. 420.0004." | part new, part existing |
| 10 | State waives sovereign immunity for housing-discrimination causes of action under this section | "In accordance with s. 13, Art. X of the State Constitution, the state, for itself and its agencies or political subdivisions, waives sovereign immunity for a cause of action based upon the application of this section. Such waiver is limited only to actions brought under this section." | new |
| 11 | Local governments may give density bonuses to landowners who donate land for affordable housing, including for military families | "A local government may provide density bonus incentives pursuant to this section to any landowner who voluntarily donates fee simple interest in real property to the local government for the purpose of assisting the local government in providing affordable housing, including housing that is affordable for military families receiving the basic allowance for housing." | part new, part existing |
| 12 | OPPAGA must evaluate mezzanine finance and tiny homes | "The Office of Program Policy Analysis and Government Accountability (OPPAGA) shall evaluate the efficacy of using mezzanine finance, or second-position short-term debt, to stimulate the construction of owner-occupied housing that is affordable as defined in s. 420.0004(3), Florida Statutes, in this state. OPPAGA shall also evaluate the potential of tiny homes in meeting the need for affordable housing in this state." | new |
| 12 | Report due to the Senate President and House Speaker | "By December 31, 2027, OPPAGA shall submit a report of its findings to the President of the Senate and the Speaker of the House of Representatives." | new |
| 13 | Effective date | "This act shall take effect July 1, 2026." | n/a |

Section 8 (s. 760.22) revises the definition of "person" for the fair-housing provisions. The stored text marks one
addition; this case does not assess it.

## 6. Outcome so far: not yet evaluable

* The act took effect 2026-07-01, five months before this draft.
* No post-enactment measurement has been identified or verified: no count of applications, approvals or units
  under the amended provisions, from any source. Candidate sources (local governments' application records, the
  Florida Housing Finance Corporation) have not been checked.
* Dated follow-ups already in the text: the notice-and-revision window closed 2026-07-01 (Section 4); first
  application of the tax changes is the 2027 property tax roll (Section 6); OPPAGA's report is due 2027-12-31 (Section 12);
  the assemblage provision sunsets 2030-07-01.
* Observation is not causation: any later change in housing supply would need its own baseline, comparator and
  method before it could be attributed to this act.

## 7. Case assessment (v1)

Separate findings, no composite score.

| # | Finding | Evidence state |
|---|---|---|
| F1 | Between filing and enactment the bill's content changed substantially: the filed parking and accessory-dwelling provisions are absent from the act, and enacted Sections 3, 4 and 6 to 12 (retroactivity, the notice window, the tax roll date, airport, fair housing, sovereign immunity, density bonus, the OPPAGA study) have no counterpart in the filed text. The tax provision was rewritten against a different statute section. | Supported (text comparison; see section 8) |
| F2 | The enacted law's new provisions are those listed in section 5. Much of the "must authorize" language in Sections 1 and 2 is unchanged prior law. | Supported (the bill's own markings) |
| F3 | Outcome: not yet evaluable (section 6). | Not yet evaluable |
| F4 | Credit and rhetoric: not assessed. The record holds no attributable statements. | Not assessed |
| F5 | What the site says about this bill: 42 sentences tested, 0 critical, 5 major, 2 minor. The lead summary presents unchanged existing law as what the bill does. See the ledger. | Supported (audit); fixes pending |

## 8. Evidence chain

Fingerprints were taken on 2026-12-01 from the official sites (public, unauthenticated fetches). The authoritative
text is the enrolled PDF; the site's stored text was checked against it: 91 percent of the stored words match the PDF in order, the
remainder being line numbers embedded in the PDF text, and **no number, date or percentage in the stored text is absent from the PDF**. This is a strong
consistency check, not a byte-for-byte verification.

| Document | URL | SHA-256 at capture |
|---|---|---|
| Bill text as filed (2026-01-09) | https://www.flsenate.gov/Session/Bill/2026/1389/BillText/Filed/PDF | `19155dc4001f0e42b87d039b0b65fdc915b0623261c516fc86eac713a739eb69` |
| Enrolled bill text (CS/CS/HB 1389, Engrossed 1) | https://www.flsenate.gov/Session/Bill/2026/1389/BillText/er/PDF | `b3d7445dfd582bd68a52c9211c69952f3da12f45f8a8c62a613bd2c3395aa671` |
| House staff bill analysis (h1389z1.HAT) | https://www.flsenate.gov/Session/Bill/2026/1389/Analyses/h1389z1.HAT.PDF | `bf99c9d7cf5d1423ea8977997678f54807c3b33063840ccdf2022ad00913dc9f` |
| Florida Senate bill page (history, versions, amendments) | https://www.flsenate.gov/Session/Bill/2026/1389 | not fingerprinted: the page embeds a per-request anti-forgery token, so two fetches never match |

* Seven roll-call pages (LegiScan) are listed in `case-hb1389-sources.csv` but are not captured: I have not confirmed that LegiScan's terms allow scraping its web pages. Official House and Senate roll-call documents should replace them.
* **Vault status: pending.** Gate 3 condition (e) needs these documents in the Object Lock evidence vault and in a signed
  nightly fingerprint list. Run `scripts/capture-case-sources.sh` on the docker host (it needs the host's snapshot volume); the next 03:45 evidence sync then copies them and signs the manifest.
  Until then the fingerprints above are unsigned.
* To verify later: re-fetch a URL and compare its SHA-256 with the table; a mismatch means the source changed.
* Same-URL change detection was **not** tested on this case: it runs on crawled campaign-site snapshots, not on legislature PDFs.

## 9. Limits

* One reviewer, an AI assistant; the layers it audited were written by a different model (Qwen 2.5 14B). No second-family grader and no human review yet.
* The "existing law versus new" split depends on the bill's own markings in the stored text; I did not compare the act with the statutes as they stood.
* This is a featured case chosen by Joe on 2026-12-01, audited in addition to any random sample.
