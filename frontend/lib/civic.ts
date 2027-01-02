/** Facts for the Civic Hub bill entry, computed from recorded roll calls only.
 *  No cause or motive is inferred here: it reports what was recorded. */
import type { RollCallOut } from "./types";

// Florida's wording for final passage. A source that words it differently yields
// no floor votes, so the page shows no vote change rather than a wrong one.
const FLOOR = /third reading/i;

const byDate = (a: RollCallOut, b: RollCallOut) => a.date.localeCompare(b.date);

export const floorVotes = (votes: RollCallOut[]) => votes.filter((v) => FLOOR.test(v.description)).sort(byDate);

export const committeeVotes = (votes: RollCallOut[]) => votes.filter((v) => !FLOOR.test(v.description)).sort(byDate);

/** Every member of the stated total is named. */
export const isComplete = (v: RollCallOut) => v.total !== null && v.votes.length === v.total;

export interface VoteChange {
  chamber: string;
  first: RollCallOut;
  last: RollCallOut;
  /** Where the first vote's "no" voters are recorded on the last vote. */
  firstNo: { total: number; yea: number; nay: number; nv: number; absent: number; notListed: number };
  yeaToNay: number;
}

export function voteChanges(votes: RollCallOut[]): VoteChange[] {
  const floor = floorVotes(votes);
  const chambers = Array.from(new Set(floor.map((v) => v.chamber).filter((c): c is string => !!c)));
  return chambers.flatMap((chamber) => {
    const calls = floor.filter((v) => v.chamber === chamber);
    const first = calls[0];
    const last = calls[calls.length - 1];
    if (first === last || !isComplete(first) || !isComplete(last)) return [];
    const later = new Map(last.votes.map((v) => [v.person_entity_id, v.vote]));
    const noIds = first.votes.filter((v) => v.vote === "Nay").map((v) => v.person_entity_id);
    const count = (value: string | undefined) => noIds.filter((id) => later.get(id) === value).length;
    const firstNo = {
      total: noIds.length, yea: count("Yea"), nay: count("Nay"), nv: count("NV"),
      absent: count("Absent"), notListed: count(undefined),
    };
    const yeaToNay = first.votes.filter((v) => v.vote === "Yea" && later.get(v.person_entity_id) === "Nay").length;
    if (firstNo.total === firstNo.nay && yeaToNay === 0) return [];
    return [{ chamber, first, last, firstNo, yeaToNay }];
  });
}
