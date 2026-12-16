import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import CivicEntry from "./page";

const BILL = {
  entity_id: "b1", bill_number: "H1", name: "An act relating to tests", session: "2026 Regular Session",
  status: "Passed", jurisdiction_name: "FL", source_system: "legiscan", full_text_url: "https://example.gov/h1",
  what_it_does: "An AI draft summary.", claims: [{ id: "c1", claim_type: "what_it_does", generated_by: "llm:x", sources: [] }],
  sponsors: [{ entity_id: "p1", name: "Ana Perez", relationship_type: "sponsor" }],
  votes: [], amendments: [], actions: [], news: [], tags: [],
};

vi.mock("@/lib/server-api", () => ({ getSourceStatus: vi.fn(async () => null), getBill: vi.fn(),
  getLegislators: vi.fn(async () => ({ p2: { party: "D", district: "HD-002" } })) }));

async function show(over: object) {
  const { getBill } = await import("@/lib/server-api");
  vi.mocked(getBill).mockResolvedValueOnce({ ...BILL, ...over } as never);
  render(await CivicEntry({ params: Promise.resolve({ id: "b1" }) }));
}

describe("Civic Hub bill entry", () => {
  it("never shows an unreviewed AI summary", async () => {
    await show({});
    expect(screen.queryByText("An AI draft summary.")).toBeNull();
    expect(screen.getByText(/No summary has been reviewed by a person yet/)).toBeTruthy();
  });

  it("shows a summary a person reviewed", async () => {
    await show({ what_it_does: "A checked summary.", claims: [{ ...BILL.claims[0], generated_by: "manual_review" }] });
    expect(screen.getByText("A checked summary.")).toBeTruthy();
  });

  it("shows the sponsor and says other advocacy records are not collected", async () => {
    await show({});
    expect(screen.getByText("Ana Perez")).toBeTruthy();
    expect(screen.getAllByText(/not yet collected/i).length).toBeGreaterThan(0);
  });

  it("shows no vote chart, comparison or question when there are no votes", async () => {
    await show({});
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.queryByText(/What changed between/)).toBeNull();
  });

  it("does not call a committee the sponsor", async () => {
    await show({ sponsors: [{ entity_id: "c1", name: "Commerce Committee", relationship_type: "sponsor", is_committee: true }, ...BILL.sponsors] });
    expect(screen.getByText(/Committee versions by: Commerce Committee/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Ana Perez" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Commerce Committee" })).toBeNull();
  });

  it("names who voted, with party and where they are from, without leaving the page", async () => {
    await show({ votes: [{ id: "v1", roll_call_id: "1", chamber: "H", description: "House: Third Reading RCS#1", date: "2026-03-04",
      yea: 0, nay: 1, nv: 0, absent: 0, total: 1, passed: false, source_url: "https://legiscan.example/1",
      votes: [{ person_entity_id: "p2", person_name: "Bo Diaz", vote: "Nay" }] }] });
    expect(screen.getByRole("link", { name: "Bo Diaz" })).toBeTruthy();
    expect(screen.getByText(/Democrat · House district 2 · Escambia and Santa Rosa counties/)).toBeTruthy();
    expect(screen.getByRole("link", { name: /this roll call on LegiScan/ })).toBeTruthy();
  });

  it("shows the approved headline, and no card that has not been approved", async () => {
    await show({ entity_id: "0b3edc73-ca8f-40df-9d98-d15e73b41da6" });
    expect(screen.getByRole("heading", { level: 1, name: /Qualifying affordable-housing projects/ })).toBeTruthy();
    expect(screen.queryByText("Who benefits?")).toBeNull();
    expect(screen.queryByText("Who bears the costs?")).toBeNull();
  });
});
