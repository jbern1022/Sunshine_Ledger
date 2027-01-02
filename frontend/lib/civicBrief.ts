/** Text a person approved for a bill's Civic Hub entry. A bill without an
 *  approved brief shows no headline and no benefit or cost cards. */
import briefs from "./data/civic-briefs.json";

export interface BriefItem {
  text: string;
  label: string;
  quote: string;
  conditions: string;
}

export interface CivicBrief {
  reviewed: string;
  headline: string;
  summary: string;
  /** The condition a reader needs before reading any card. */
  qualifying: string;
  benefits: BriefItem[];
  costs: BriefItem[];
}

export const civicBrief = (billId: string): CivicBrief | null =>
  (briefs as Record<string, CivicBrief>)[billId] ?? null;
