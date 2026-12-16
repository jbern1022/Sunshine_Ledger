import { describe, expect, it } from "vitest";
import { seat } from "./civicVoters";

describe("seat", () => {
  it("gives party, district and counties", () => {
    expect(seat({ party: "R", district: "HD-002" }, "H")).toBe("Republican · House district 2 · Escambia and Santa Rosa counties");
  });
  it("shortens a long county list", () => {
    expect(seat({ party: "D", district: "HD-005" }, "H")).toContain("Walton, Jackson, Washington and 2 more counties");
  });
  it("does not show a House seat on a Senate vote", () => {
    expect(seat({ party: "R", district: "HD-028" }, "S")).toBe("Republican · district at the time of this vote not on record");
  });
  it("says what is missing", () => {
    expect(seat(undefined, "H")).toBe("Party not recorded · district not recorded");
  });
});
