/** Who a voter is: party, district and the counties it covers. */
import { t } from "./i18n";
import counties from "./data/fl_district_counties.json";

// Copied from backend/app/data/fl_district_counties.json (the frontend image can't read the backend's).
const COUNTIES = counties as unknown as Record<string, [string, number][]>;

export interface Seat {
  party: string | null;
  district: string | null;
}

export function partyName(party: string | null | undefined): string {
  if (party === "D") return t("civic.party.D");
  if (party === "R") return t("civic.party.R");
  return party || t("civic.party.unknown");
}

export function seat(person: Seat | undefined, chamberVoted: string | null): string {
  const party = partyName(person?.party);
  const code = person?.district;
  if (!code) return `${party} · ${t("civic.seat.unknown")}`;
  const [chamber, number] = code.split("-");
  const expected = chamberVoted === "H" ? "HD" : chamberVoted === "S" ? "SD" : chamber;
  // The record holds today's seat. A seat in the other chamber cannot be the one held at this vote.
  if (chamber !== expected) return `${party} · ${t("civic.seat.notAtVote")}`;
  const district = t(chamber === "SD" ? "civic.seat.senate" : "civic.seat.house", { number: Number(number) });
  const names = (COUNTIES[code] ?? []).map(([name]) => name);
  if (names.length === 0) return `${party} · ${district}`;
  const shown = names.length > 3 ? [...names.slice(0, 3), t("civic.seat.more", { count: names.length - 3 })] : names;
  const listed = shown.length > 1 ? `${shown.slice(0, -1).join(", ")} and ${shown[shown.length - 1]}` : shown[0];
  return `${party} · ${district} · ${listed} ${names.length === 1 ? "County" : "counties"}`;
}
