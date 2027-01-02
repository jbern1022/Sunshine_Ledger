export interface SourceOut {
  id: string;
  url: string;
  publisher: string | null;
  document_reference?: string | null;
  source_type: string;
  retrieved_at: string;
}

export interface ClaimOut {
  id: string;
  claim_type: "what_it_does" | "who_it_affects" | "status_update";
  claim_text: string;
  generated_by: string;
  source_count: number;
  sources: SourceOut[];
}

export interface SponsorOut {
  entity_id: string;
  name: string;
  relationship_type: string;
  /** A committee listed as sponsor of a committee substitute, not a person. */
  is_committee?: boolean;
}

/** One badge assigned to a bill. `bill_tag_id` (not the tag's own id)
 *  identifies this specific assignment -- needed if a hide/reactivate
 *  control is ever added client-side. */
export interface TagOut {
  bill_tag_id: string;
  slug: string;
  label: string;
  tag_source: string;
  active: boolean;
}

/** A badge category and how many bills currently carry it (active only),
 *  for building a filter -- same "options come from the data" pattern as
 *  StatusCount. */
export interface TagCount {
  slug: string;
  label: string;
  count: number;
}

export interface BillListItem {
  entity_id: string;
  bill_number: string;
  /** The bill's actual title, distinct from its number. */
  name: string;
  session: string;
  chamber: string | null;
  status: string;
  jurisdiction_level: string | null;
  jurisdiction_name: string | null;
  geo_scope_type: string | null;
  geo_scope_names: string[];
  introduced_date: string | null;
  last_action_date: string | null;
  last_action?: string | null;
  what_it_does: string | null;
  source_count: number;
  full_text_url: string | null;
  primary_sponsor: string | null;
  tags: TagOut[];
  /** legiscan | legistar | iqm2: which data source the bill came from. */
  source_system?: string | null;
  /** The source's own type for city items ("Discussion Item") and its kind. */
  item_type?: string | null;
  item_kind?: "legislation" | "discussion" | "agenda" | "other";
}

export interface IndividualVoteOut {
  person_entity_id: string;
  person_name: string;
  vote: string;
}

/** A single roll-call vote. Plain facts only -- tallies and who voted which
 *  way, sourced from LegiScan. Not a score or a characterization of anyone. */
export interface RollCallOut {
  id: string;
  roll_call_id: string;
  chamber: string | null;
  description: string;
  date: string;
  yea: number | null;
  nay: number | null;
  nv: number | null;
  absent: number | null;
  total: number | null;
  passed: boolean;
  source_url: string | null;
  votes: IndividualVoteOut[];
}

/** One amendment timeline entry. `amendment_text` is null until the
 *  opt-in backfill (see backend/app/pipeline/amendments.py) has fetched
 *  it -- the diff view only renders once it's present. */
/** ACS/BLS context for one of the bill's badges, at one geography. */
export interface DemographicMetric {
  label: string;
  estimate: number | null;
  /** Always present for ACS (90% margin of error); null for BLS series. */
  margin_of_error: number | null;
  unit: string;
}

export interface DemographicOverlay {
  badge_slug: string;
  badge_label: string;
  source: "acs" | "bls" | string;
  /** district: the primary sponsor's district (state bills); county: city items. */
  geography_type: "district" | "county" | string;
  geography_id: string;
  as_of: string;
  metrics: DemographicMetric[];
}

export interface AmendmentOut {
  id: string;
  amendment_id: number | null;
  date: string;
  chamber: string | null;
  adopted: boolean;
  description: string | null;
  amendment_text: string | null;
  /** From the bill's flsenate.gov page, once synced. */
  number?: string | null;
  label?: string | null;
  sponsor?: string | null;
  last_action?: string | null;
}

/** One step of a state bill's official action history (LegiScan). */
export interface ActionOut {
  date: string;
  chamber: string | null;
  action: string;
  important: boolean;
}

/** The latest staff analysis's Effect and Fiscal Impact sections, quoted. */
export interface StaffAnalysisExcerpt {
  committee: string | null;
  analysis_date: string | null;
  source_url: string;
  effect: string | null;
  fiscal: string | null;
  truncated: boolean;
  analyses_count: number;
  is_latest: boolean;
}

export interface BillDetail extends BillListItem {
  last_action: string | null;
  /** ACS/BLS figures for the bill's area, per badge (GET /bills/{id}). */
  demographic_overlays?: DemographicOverlay[];
  full_text: string | null;
  civic?: { brief_items: Record<string, unknown>[]; sections: Record<string, string> };
  statute_sections?: number;
  rule_delegations?: { agency: string | null; modal: string; quote: string }[];
  sponsors: SponsorOut[];
  claims: ClaimOut[];
  news: NewsItemOut[];
  votes: RollCallOut[];
  amendments: AmendmentOut[];
  /** Oldest first; empty for local bills. */
  actions?: ActionOut[];
  layers: BillLayers;
  has_staff_analysis: boolean;
  staff_analysis?: StaffAnalysisExcerpt | null;
  /** When the bill says it takes effect, from its own text. */
  effective?: { when: string; has_exceptions: boolean } | null;
  provision_dates?: ProvisionDate[];
  /** Filed vs current text, when both are stored (see TextComparison). */
  text_versions?: TextVersions | null;
  /** Statements under challenge: labelled on the page, never hidden. */
  disputes?: DisputeOut[];
  /** Every correction on this bill, oldest first, all severities. */
  corrections?: CorrectionOut[];
  /** Verified right-of-reply responses, superseded ones included. */
  responses?: ResponseOut[];
}

export type ChangeType = "update" | "correction" | "clarification" | "retraction" | "source_correction";
export type Severity = "minor" | "material" | "critical";

export interface DisputeOut {
  flag_id: string;
  object_type: string;
  object_id: string | null;
  category: string;
  severity: Severity | null;
  disputed_since: string;
}

export interface EvidenceLink {
  url: string;
  role?: "supporting" | "challenging" | "contradicting";
  note?: string | null;
}

export interface CorrectionOut {
  id: string;
  bill_entity_id: string;
  object_type: string;
  object_id: string | null;
  prior_version: number | null;
  current_version: number | null;
  prior_text: string | null;
  current_text: string | null;
  change_type: ChangeType;
  severity: Severity;
  trigger: "challenge" | "internal_review" | "source_change" | "methodology_change";
  explanation: string;
  evidence_links: EvidenceLink[];
  origin: string | null;
  was_reviewed: boolean | null;
  methodology_version: string | null;
  decided_at: string;
  decided_by_label: string;
}

/** A /corrections log entry. */
export interface CorrectionLogEntry extends CorrectionOut {
  bill_number: string | null;
  bill_name: string | null;
}

export interface ResponseOut {
  id: string;
  bill_entity_id: string;
  object_type: string;
  object_id: string | null;
  responder_name: string;
  responder_role: string | null;
  text: string;
  full_text_url: string | null;
  verified_via: string;
  received_at: string;
  superseded_by_id: string | null;
}

export interface TextVersion {
  version_type: string | null;
  version_date: string | null;
  url: string | null;
  characters: number;
}

export interface TextVersions {
  filed: TextVersion;
  current: TextVersion;
}

export interface FiledText extends TextVersion {
  text: string;
}

export interface BillListResponse {
  total: number;
  items: BillListItem[];
}

export interface CountyFeatureProperties {
  scope_type: string;
  scope_name: string;
  bill_count: number;
  source: string | null;
}

/** Sponsorship activity per legislative district — NOT geographic impact.
 *  `bill_count` is how many tracked bills that district's legislator filed.
 *  See the /map/districts docstring before reusing this anywhere. */
export interface DistrictLegislator {
  entity_id: string;
  name: string;
}

export interface DistrictFeatureProperties {
  scope_type: string;
  scope_name: string;
  chamber: string;
  bill_count: number;
  legislators: DistrictLegislator[];
  source: string | null;
}

export interface NewsItemOut {
  id: string;
  title: string;
  url: string;
  publisher: string | null;
  published_date: string | null;
}

export type ChallengeCategory = "factually_wrong" | "misleading" | "wrong_source" | "outdated" | "wrong_entity" | "other";
export type ChallengeObjectType = "bill" | "claim" | "bill_layer" | "amendment" | "vote" | "page_copy";

/** A challenge ("Flag this"): see the correction-process spec. */
export interface FlagCreate {
  bill_entity_id: string;
  claim_id?: string | null;
  object_type?: ChallengeObjectType;
  object_id?: string | null;
  object_version?: number | null;
  category?: ChallengeCategory;
  reason_text: string;
  evidence_url?: string | null;
  evidence_text?: string | null;
  is_named_party?: boolean;
  reporter_email?: string | null;
}

export interface CountyFeatureCollection {
  type: "FeatureCollection";
  features: Array<{
    type: "Feature";
    geometry: unknown;
    properties: CountyFeatureProperties;
  }>;
}

export interface DistrictFeatureCollection {
  type: "FeatureCollection";
  features: Array<{
    type: "Feature";
    geometry: unknown;
    properties: DistrictFeatureProperties;
  }>;
}

/** Published election dates (BRD 5.8). Deliberately carries no candidate,
 *  party, or outcome data — the BRD permits the calendar but rules out
 *  scoring and predictive claims at MVP. */
export interface ElectionEvent {
  date: string;
  label: string;
  kind: string;
  /** Caveat shown with the date, e.g. that counties may differ. Empty when none. */
  note: string;
  is_past: boolean;
  days_away: number;
}

export interface ElectionCalendar {
  state: string;
  year: number;
  source: { name: string; url: string };
  verify_by: string;
  as_of: string;
  next_event: ElectionEvent | null;
  events: ElectionEvent[];
}

/** A legislator who sponsors tracked bills. Counts are plain facts drawn
 *  from bill records — deliberately not a ranking or an activity score. */
/** A bill's active topic badge, for filtering a legislator's record. */
export interface BillTopic {
  slug: string;
  label: string;
}

export interface PersonListItem {
  entity_id: string;
  name: string;
  district: string | null;
  role: string | null;
  party: string | null;
  jurisdiction_name: string | null;
  sponsored_count: number;
  /** A committee LegiScan lists as a bill sponsor, not a person. */
  is_committee?: boolean;
}

export interface PersonBillItem {
  entity_id: string;
  bill_number: string;
  name: string;
  status: string;
  relationship_type: string;
  last_action_date: string | null;
  what_it_does: string | null;
  tags?: BillTopic[];
}

/** One roll-call vote this legislator cast. Plain fact only -- how they
 *  voted, not a score or a consistency judgement. */
export interface PersonVoteItem {
  entity_id: string;
  bill_number: string;
  bill_name: string;
  vote: string;
  roll_call_description: string | null;
  date: string | null;
  roll_call_id?: string | null;
  /** "floor" (a Third/Second Reading roll call) or "committee". */
  stage?: string;
  source_url?: string | null;
  tags?: BillTopic[];
}

export interface PersonTenure {
  office: string;
  district: number | null;
  start_date: string;
  scheduled_end: string | null;
  end_date: string | null;
  end_reason: string | null;
  end_reason_source_url: string | null;
  label: string | null;
}

export interface PersonDetail extends PersonListItem {
  /** Dated terms in office; a finished one carries its "Former ..." label. */
  tenures?: PersonTenure[];
  /** Set when every recorded term has ended. */
  former_label?: string | null;
  bills: PersonBillItem[];
  votes: PersonVoteItem[];
}

export interface PersonListResponse {
  total: number;
  items: PersonListItem[];
}

/** A status and how many bills carry it. Options come from the data rather
 *  than a hardcoded list, because the three sources use different
 *  vocabularies and any fixed list would drift. */
export interface SessionCount {
  session: string;
  count: number;
}

export interface StatusCount {
  status: string;
  count: number;
}

export type LayerKey = "bill_says" | "interpretation" | "expected_effect";
export type Origin = "bill_text" | "legislative_staff" | "sunshine_ledger_ai";

export interface QuotedClause {
  text: string;
  /** The bill's own sentence stating it, checked word for word. */
  quote: string;
}

export interface LayerItem {
  text: string;
  section_ref: string | null;
  statute_ref?: string | null;
  restates_existing_law?: boolean | null;
  also_in?: { quote: string; section_ref: string | null; statute_ref: string | null }[];
  quote: string | null;
  assumptions: string[];
  affected_groups: string[];
  /** Who it affects only. */
  group?: string | null;
  change_kind?: string | null;
  conditions?: QuotedClause[];
  exceptions?: QuotedClause[];
}

export interface LayerVersion {
  id: string;
  version: number;
  evidence_state: "supported" | "insufficient_evidence";
  review_status: "not_reviewed" | "reviewed";
  reviewed_at: string | null;
  scope_note: string;
  items: LayerItem[];
  generated_by: string;
  method_version: string;
  created_at: string;
  superseded_at: string | null;
  sources: SourceOut[];
}

export interface LayerBlock {
  origin: Origin;
  current: LayerVersion;
  earlier_versions: LayerVersion[];
}

export type BillLayers = Record<LayerKey, LayerBlock[]> & {
  /** Group-level applicability, rendered by WhoItAffects, not BillLayers. */
  who_it_affects?: LayerBlock[];
};

/** One data source's freshness and coverage (GET /sources/status). */
export interface SourceStatus {
  key: string;
  label: string;
  jurisdiction: string | null;
  schedule: string;
  note: string;
  last_checked_at: string | null;
  stale: boolean;
  bill_count: number | null;
  bills_with_text: number | null;
}

/** One Monday-start week of activity totals (GET /usage/weekly). */
export interface UsageWeek {
  week_start: string;
  week_end: string;
  /** False while the week is still filling in. */
  complete: boolean;
  page_views: number;
  bill_reads: number;
  source_clicks: number;
  page_views_by_kind: Record<string, number>;
  /** null when the week has no bill reads. */
  source_clicks_per_100_bill_reads: number | null;
}

export interface UsageWeekly {
  counting_since: string | null;
  weeks: UsageWeek[];
}

/** A date that applies to particular provisions, not the whole act. */
export interface ProvisionDate {
  kind: "retroactive" | "tax_roll" | "expires" | "takes_effect" | "deadline" | string;
  when: string;
  date: string | null;
  section: string | null;
  scopes: string[];
  quote: string;
}

/** One collected statement from /promises: verbatim text plus where it came from. */
export interface PromiseStatement {
  id: string;
  quote: string;
  source_url: string;
  captured_at: string;
  review_state: "unreviewed" | "flagged" | "approved";
  review_label: string;
  automated_labels: { commitment_type?: string; topics?: string[]; automated?: boolean; overridden_by_reviewer?: boolean };
  snapshot: { id: string; fetched_at: string; content_hash: string | null; internet_archive_capture: string | null };
  official: {
    name: string;
    chamber: "house" | "senate";
    district: number;
    party: string | null;
    result_status: "unofficial" | "certified";
    office_status: string | null;
  };
}

export interface PromiseList {
  disclosure: string;
  total: number;
  items: PromiseStatement[];
}

export type DistrictChamber = "house" | "senate" | "us_house";
export interface DistrictListItem { code: string; chamber: DistrictChamber; number: number }
export interface DistrictList {
  map_plan: { key: string; name: string; effective_from: string } | null;
  congressional_map_plan?: { key: string; name: string; effective_from: string } | null;
  total: number;
  items: DistrictListItem[];
}
export interface DistrictMetric {
  label: string;
  unit: string | null;
  estimate: number | null;
  margin_of_error: number | null;
  reliability: "ok" | "high_moe" | "suppressed" | "unknown";
  suppressed: boolean;
}
export interface DistrictDetail {
  code: string;
  chamber: DistrictChamber;
  number: number;
  map_plan: { key: string; name: string; effective_from: string; effective_to: string | null };
  members: {
    person_entity_id: string;
    name: string;
    party: string | null;
    start_date: string | null;
    end_date: string | null;
    end_reason: string | null;
    current: boolean;
    basis: "tenure" | "current_roster";
  }[];
  sponsored_bills: {
    total: number;
    note: string;
    items: { entity_id: string; bill_number: string; name: string; status: string; last_action_date: string | null }[];
  };
  census_profile: {
    population: "residents";
    label: string;
    source: string;
    profile: { badge_slug: string; badge_label: string; vintage: string; metrics: DistrictMetric[] }[];
  };
}

/** Florida places a federal bill's text names (GET /bills/{id}/florida-places). */
export interface FloridaPlaceFinding {
  kind: "state" | "county" | "municipality" | "named_place" | "disaster";
  name: string;
  counties: string[];
  section: string | null;
  quote: string;
}
export interface FloridaPlaces {
  label: string;
  not_covered: string;
  method_version?: string;
  text_version: { type: string | null; date: string | null; source_url: string } | null;
  findings: FloridaPlaceFinding[];
}

export interface EarmarkItem {
  id: string;
  chamber: "house" | "senate";
  fiscal_year: number;
  stage: "requested" | "included" | "enacted";
  stage_label: string;
  district: string;
  person_id: string | null;
  member: string;
  party: string | null;
  subcommittee: string;
  recipient: string;
  description: string;
  recipient_address: string | null;
  amount: number | null;
  member_url: string | null;
  source_url: string;
}

export interface EarmarkList {
  note: string;
  total: number;
  items: EarmarkItem[];
}
