import { describe, expect, it } from "vitest";
import { committeeVotes, floorVotes, isComplete, voteChanges } from "./civic";
import type { RollCallOut } from "./types";

function call(date: string, chamber: string, description: string, cast: Record<string, string>, over: Partial<RollCallOut> = {}): RollCallOut {
  const values = Object.values(cast);
  const n = (v: string) => values.filter((x) => x === v).length;
  return {
    id: date + chamber, roll_call_id: date + chamber, chamber, description, date,
    yea: n("Yea"), nay: n("Nay"), nv: n("NV"), absent: n("Absent"), total: values.length, passed: true, source_url: null,
    votes: Object.entries(cast).map(([id, vote]) => ({ person_entity_id: id, person_name: id, vote })),
    ...over,
  };
}

const first = call("2026-03-04", "H", "House: Third Reading RCS#1", { a: "Nay", b: "Nay", c: "Nay", d: "Yea" });
const last = call("2026-03-12", "H", "House: Third Reading RCS#2", { a: "Yea", b: "Nay", c: "NV", d: "Nay" });
const committee = call("2026-02-11", "H", "House Housing Subcommittee", { a: "Yea" });

describe("civic vote facts", () => {
  it("splits committee votes from floor votes, oldest first", () => {
    expect(floorVotes([last, committee, first])).toEqual([first, last]);
    expect(committeeVotes([last, committee, first])).toEqual([committee]);
  });

  it("follows each first-vote 'no' to the last vote in the same chamber", () => {
    const [change] = voteChanges([committee, last, first]);
    expect(change.chamber).toBe("H");
    expect(change.firstNo).toEqual({ total: 3, yea: 1, nay: 1, nv: 1, absent: 0, notListed: 0 });
    expect(change.yeaToNay).toBe(1);
  });

  it("says nothing with one floor vote, or when nothing moved", () => {
    expect(voteChanges([first])).toEqual([]);
    expect(voteChanges([first, { ...first, id: "x", date: "2026-03-09" }])).toEqual([]);
    expect(voteChanges([])).toEqual([]);
  });

  it("does not compare a roll call whose names don't add up to its total", () => {
    const short = { ...last, total: 9 };
    expect(isComplete(short)).toBe(false);
    expect(voteChanges([first, short])).toEqual([]);
  });

  it("never compares across chambers", () => {
    expect(voteChanges([first, call("2026-03-06", "S", "Senate: Third Reading", { a: "Yea" })])).toEqual([]);
  });
});
