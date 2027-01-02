import { ReadOnlyError } from "./errors";
import type { ImpactLensResponse } from "./impactLens";
import type {
  BillDetail,
  BillListResponse,
  CountyFeatureCollection,
  DistrictFeatureCollection,
  ElectionCalendar,
  FlagCreate,
  PersonDetail,
  PersonListResponse,
  SourceStatus,
  UsageWeekly,
  FiledText,
  SessionCount,
  StatusCount,
  TagCount,
} from "./types";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export interface BillSearchParams {
  q?: string;
  jurisdiction_name?: string;
  jurisdiction_level?: string;
  status?: string;
  session?: string;
  geo_scope_name?: string;
  tag?: string;
  sponsor_entity_id?: string;
  district?: string;
  limit?: number;
  offset?: number;
}

export async function fetchBills(params: BillSearchParams = {}): Promise<BillListResponse> {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== "") search.set(key, String(value));
  });

  const res = await fetch(`${API_URL}/bills?${search.toString()}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to fetch bills: ${res.status}`);
  return res.json();
}

/** Full text of a bill, or of one amendment, for pages too large to carry it. */
export async function fetchText(path: `/bills/${string}/text`): Promise<string> {
  const res = await fetch(`${API_URL}${path}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`text ${res.status}`);
  return (await res.json()).text;
}

export interface StatuteVersion {
  bill_section: number;
  statute: string;
  action: "amended" | "created" | "reenacted" | "repealed";
  before: string;
  after: string;
  url: string;
}

export async function fetchStatutes(entityId: string): Promise<StatuteVersion[]> {
  const res = await fetch(`${API_URL}/bills/${entityId}/statutes`, { cache: "no-store" });
  if (!res.ok) throw new Error(`statutes ${res.status}`);
  return res.json();
}

export async function fetchBill(entityId: string): Promise<BillDetail> {
  const res = await fetch(`${API_URL}/bills/${entityId}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to fetch bill: ${res.status}`);
  return res.json();
}

/** What the Impact Lens needs for one bill. Read-only; the reader's answers are
 *  never sent anywhere. */
export async function fetchImpactLens(entityId: string): Promise<ImpactLensResponse> {
  const res = await fetch(`${API_URL}/bills/${entityId}/impact-lens`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to fetch the Impact Lens: ${res.status}`);
  return res.json();
}

export async function fetchCountyGeoJSON(): Promise<CountyFeatureCollection> {
  const res = await fetch(`${API_URL}/map/counties`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to fetch map data: ${res.status}`);
  return res.json();
}

/** Sponsorship activity by legislative district — a different measure than
 *  fetchCountyGeoJSON's geographic impact. Don't mix the two. */
export async function fetchDistrictGeoJSON(): Promise<DistrictFeatureCollection> {
  const res = await fetch(`${API_URL}/map/districts`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to fetch district data: ${res.status}`);
  return res.json();
}

export async function submitFlag(payload: FlagCreate): Promise<void> {
  const res = await fetch(`${API_URL}/flags`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    if (body?.read_only) throw new ReadOnlyError(body.detail);
    throw new Error(body?.detail ?? `Failed to submit flag: ${res.status}`);
  }
}

export async function fetchElections(state?: string): Promise<ElectionCalendar> {
  const qs = state ? `?state=${encodeURIComponent(state)}` : "";
  const res = await fetch(`${API_URL}/elections${qs}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to fetch election calendar: ${res.status}`);
  return res.json();
}

export async function fetchPeople(
  params: { q?: string; kind?: "legislator" | "committee"; district?: string; limit?: number; offset?: number } = {},
): Promise<PersonListResponse> {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== "") search.set(k, String(v));
  });
  const res = await fetch(`${API_URL}/people?${search.toString()}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to fetch legislators: ${res.status}`);
  return res.json();
}

export async function fetchPerson(entityId: string): Promise<PersonDetail> {
  const res = await fetch(`${API_URL}/people/${entityId}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to fetch legislator: ${res.status}`);
  return res.json();
}

export async function fetchSessions(jurisdictionName?: string): Promise<SessionCount[]> {
  const qs = jurisdictionName ? `?jurisdiction_name=${encodeURIComponent(jurisdictionName)}` : "";
  const res = await fetch(`${API_URL}/bills/sessions${qs}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to fetch sessions: ${res.status}`);
  return res.json();
}

export async function fetchStatuses(jurisdictionName?: string): Promise<StatusCount[]> {
  const qs = jurisdictionName ? `?jurisdiction_name=${encodeURIComponent(jurisdictionName)}` : "";
  const res = await fetch(`${API_URL}/bills/statuses${qs}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to fetch statuses: ${res.status}`);
  return res.json();
}

export async function fetchTags(): Promise<TagCount[]> {
  const res = await fetch(`${API_URL}/bills/tags`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to fetch tags: ${res.status}`);
  return res.json();
}

export async function fetchFiledText(entityId: string): Promise<FiledText> {
  const res = await fetch(`${API_URL}/bills/${entityId}/versions/filed`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to fetch the filed text: ${res.status}`);
  return res.json();
}

export async function fetchSourceStatus(): Promise<SourceStatus[]> {
  const res = await fetch(`${API_URL}/sources/status`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Failed to fetch source status: ${res.status}`);
  return res.json();
}

/** Public weekly activity totals; null when the counts are switched off (404). */
export async function fetchUsageWeekly(): Promise<UsageWeekly | null> {
  const res = await fetch(`${API_URL}/usage/weekly`, { cache: "no-store" });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`Failed to fetch usage totals: ${res.status}`);
  return res.json();
}

/** Flag a collected promise statement; flagged statements are reviewed first. */
export async function flagPromise(id: string, reason_text: string): Promise<void> {
  const res = await fetch(`${API_URL}/promises/${id}/flag`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reason_text }),
  });
  if (!res.ok) throw new Error(`Failed to flag: ${res.status}`);
}

// ---- promise review (admin) ----------------------------------------------------------
// The reviewer's username and password are kept only in the page's memory and
// sent as HTTP Basic credentials on each call; they are never stored.

export interface AdminPromise {
  id: string;
  quote: string;
  source_url: string;
  review_state: string;
  review_label: string;
  flag_count: number;
  open_flags: string[];
  automated_labels: { commitment_type?: string; topics?: string[] };
  official: { name: string; chamber: string; district: number };
  snapshot: { fetched_at: string; content_hash: string | null };
}

function basic(user: string, pass: string): HeadersInit {
  return { Authorization: `Basic ${btoa(`${user}:${pass}`)}` };
}

export async function fetchPromiseQueue(user: string, pass: string): Promise<{ total: number; items: AdminPromise[] }> {
  // Same-origin proxy (app/admin/api/promises): Cloudflare Access blocks cross-origin calls to the API's admin paths.
  const res = await fetch(`/admin/api/promises/queue?limit=50`, { headers: basic(user, pass), cache: "no-store" });
  if (res.status === 401) throw new Error("unauthorized");
  if (!res.ok) throw new Error(`Failed to load the queue: ${res.status}`);
  return res.json();
}

export type ReviewAction = "approve" | "reject" | "not_a_commitment" | "reclassify" | "unflag";

export async function reviewPromise(
  user: string, pass: string, id: string, body: { action: ReviewAction; note?: string; classification?: string },
): Promise<void> {
  const res = await fetch(`/admin/api/promises/${id}/review`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...basic(user, pass) },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`Review failed: ${res.status}`);
}
