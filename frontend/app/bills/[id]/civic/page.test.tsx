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

vi.mock("@/lib/server-api", () => ({ getSourceStatus: vi.fn(async () => null), getBill: vi.fn() }));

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
});
