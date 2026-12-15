import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import BillPage, { generateMetadata } from "./page";
import * as serverApi from "@/lib/server-api";
import type { BillDetail } from "@/lib/types";

vi.mock("@/lib/server-api", () => ({
  getBill: vi.fn(),
  getFloridaPlaces: vi.fn(() => Promise.resolve(null)),
  getSourceStatus: vi.fn(() => Promise.resolve(null)),
}));

const { notFoundMock } = vi.hoisted(() => ({
  notFoundMock: vi.fn(() => {
    throw new Error("NEXT_NOT_FOUND");
  }),
}));
vi.mock("next/navigation", () => ({
  notFound: notFoundMock,
}));

// BillPage is an async Server Component -- no client interactivity, so it
// can be invoked directly as a function (the same thing Next.js does) and
// the resolved element handed to render(), without needing a server runtime.
async function renderBillPage(id = "bill-1") {
  const element = await BillPage({ params: Promise.resolve({ id }) });
  render(element);
}

async function renderBillPageWithContainer(id = "bill-1") {
  const element = await BillPage({ params: Promise.resolve({ id }) });
  return render(element);
}

const baseBill: BillDetail = {
  entity_id: "bill-1",
  bill_number: "HB 123",
  name: "An Act Relating to Something",
  session: "2026 Regular Session",
  chamber: "House",
  status: "In Committee",
  jurisdiction_level: "state",
  jurisdiction_name: "FL",
  geo_scope_type: "statewide",
  geo_scope_names: ["FL"],
  introduced_date: "2026-01-01",
  last_action_date: "2026-02-01",
  what_it_does: "This bill does a thing.",
  source_count: 1,
  full_text_url: "https://example.com/bill",
  full_text: null,
  primary_sponsor: "Jane Smith",
  tags: [],
  last_action: "Referred to committee",
  sponsors: [],
  claims: [],
  news: [],
  votes: [],
  amendments: [],
  layers: { bill_says: [], interpretation: [], expected_effect: [] },
  has_staff_analysis: false,
};

describe("BillPage", () => {
  beforeEach(() => {
    vi.mocked(serverApi.getBill).mockReset();
    notFoundMock.mockClear();
  });

  it("calls notFound() when the bill doesn't exist", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce(null);
    await expect(renderBillPage("missing")).rejects.toThrow("NEXT_NOT_FOUND");
    expect(notFoundMock).toHaveBeenCalled();
  });

  it("leads with status and the bill's own effective date", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      status: "Passed",
      last_action: "Chapter No. 2026-12",
      effective: { when: "July 1, 2026", has_exceptions: true },
    });
    await renderBillPage();
    expect(screen.getByText("Status:")).toBeInTheDocument();
    expect(screen.getByText(/Chapter No\. 2026-12/)).toBeInTheDocument();
    expect(screen.getByText("Takes effect:")).toBeInTheDocument();
    expect(screen.getByText("July 1, 2026", { exact: false })).toBeInTheDocument();
    expect(screen.getByText(/some sections have their own dates/)).toBeInTheDocument();
  });

  it("lists provisions that carry their own dates", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      status: "Passed",
      effective: { when: "July 1, 2026", has_exceptions: false },
      provision_dates: [{
        kind: "expires", when: "July 1, 2030", date: "2030-07-01", section: "Section 1",
        scopes: ["s. 125.01055(7)(a)2."], quote: "This subparagraph expires July 1, 2030.",
      }],
    });
    await renderBillPage();
    expect(screen.getByText(/some sections have their own dates/)).toBeInTheDocument();
    expect(screen.getByText("1 provision has its own date")).toBeInTheDocument();
    expect(screen.getByText("Expires July 1, 2030")).toBeInTheDocument();
    expect(screen.getByText(/Section 1; s\. 125\.01055\(7\)\(a\)2\./)).toBeInTheDocument();
  });

  it("says a dead bill would have taken effect", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      status: "Failed",
      effective: { when: "upon becoming a law", has_exceptions: false },
    });
    await renderBillPage();
    expect(screen.getByText("Would have taken effect:")).toBeInTheDocument();
  });

  it("tells 'none recorded' apart from 'not collected'", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({ ...baseBill, source_system: "legiscan" });
    await renderBillPage();
    expect(screen.getByText(/No recorded roll-call votes for this bill/)).toBeInTheDocument();
    expect(screen.getByText(/No amendments recorded for this bill/)).toBeInTheDocument();
  });

  it("says city bills' votes and amendments aren't collected", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      source_system: "legistar",
      jurisdiction_level: "city",
      jurisdiction_name: "Jacksonville",
    });
    await renderBillPage();
    expect(screen.getByText(/Roll-call votes aren't collected for city legislation/)).toBeInTheDocument();
    expect(screen.getByText(/Amendments aren't collected for city legislation/)).toBeInTheDocument();
  });

  it("labels a city agenda item that isn't legislation and skips bill-only sections", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      name: "*",
      source_system: "iqm2",
      jurisdiction_level: "city",
      jurisdiction_name: "Miami",
      item_type: "Discussion Item",
      item_kind: "discussion",
      effective: { when: "July 1, 2026", has_exceptions: false },
    });
    await renderBillPage();
    expect(screen.getByText("Untitled item")).toBeInTheDocument();
    expect(screen.getByText(/A record from Miami's agenda \(Discussion Item\), not legislation/)).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Votes" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Amendment history" })).not.toBeInTheDocument();
    expect(screen.queryByText(/takes effect/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Who it affects" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "What it does" })).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "About this item" })).toBeInTheDocument();
    expect(screen.getByText(/It may call this a bill; it isn.t one/)).toBeInTheDocument();
  });

  it("shows who offered an amendment and its last action when flsenate.gov data is present", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      amendments: [{
        id: "a1", amendment_id: null, date: "2026-02-24", chamber: "House", adopted: true,
        description: "House Committee Amendment #789001", amendment_text: null,
        number: "789001", label: "Amendment to Amendment (406455)", sponsor: "Duggan", last_action: "Adopted",
      }],
    });
    await renderBillPage();
    expect(screen.getByText(/Amendment to Amendment \(406455\) filed 2026-02-24/)).toBeInTheDocument();
    expect(screen.getByText(/offered by Duggan/)).toBeInTheDocument();
    expect(screen.getByText(/last action: Adopted/)).toBeInTheDocument();
  });

  it("renders the core header fields", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce(baseBill);
    await renderBillPage();

    expect(screen.getByRole("heading", { name: "HB 123" })).toBeInTheDocument();
    expect(screen.getByText("An Act Relating to Something")).toBeInTheDocument();
    expect(screen.getByText("FL")).toBeInTheDocument();
    expect(screen.getByText("House")).toBeInTheDocument();
  });

  it("renders topic badges when the bill has tags", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      tags: [{ bill_tag_id: "bt1", slug: "housing", label: "Housing", tag_source: "legiscan", active: true }],
    });
    await renderBillPage();

    expect(screen.getByRole("link", { name: "Housing" })).toHaveAttribute("href", "/?tag=housing");
  });

  it("only renders 'What it does' when a summary exists", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({ ...baseBill, what_it_does: null });
    await renderBillPage();
    expect(screen.queryByText("What it does")).not.toBeInTheDocument();
  });

  it("renders the layers view instead of What it does when a layer block is present", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      layers: {
        bill_says: [],
        interpretation: [
          {
            origin: "sunshine_ledger_ai",
            current: {
              id: "lv1",
              version: 1,
              evidence_state: "supported",
              review_status: "not_reviewed",
              reviewed_at: null,
              scope_note: "",
              items: [{ text: "Interp text", section_ref: null, quote: null, assumptions: [], affected_groups: [] }],
              generated_by: "llm:llama3.1",
              method_version: "v1",
              created_at: "2026-02-01T00:00:00Z",
              superseded_at: null,
              sources: [],
            },
            earlier_versions: [],
          },
        ],
        expected_effect: [],
      },
    });
    await renderBillPage();

    expect(screen.getByRole("heading", { name: "Interpretation" })).toBeInTheDocument();
    expect(screen.getByText("Interp text")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "What it does" })).not.toBeInTheDocument();
  });

  it("shows the structured Who it affects block next to the layers, worded by status", async () => {
    const version = {
      id: "w1", version: 1, evidence_state: "supported" as const, review_status: "not_reviewed" as const,
      reviewed_at: null, scope_note: "Bill text", generated_by: "llm:qwen2.5:14b", method_version: "who/1",
      created_at: "2026-10-01T00:00:00Z", superseded_at: null, sources: [],
      items: [{ text: "Must file a yearly report.", group: "Landlords", change_kind: "obligation",
                quote: "A landlord shall file a report.", section_ref: "Section 1", conditions: [], exceptions: [],
                assumptions: [], affected_groups: ["Landlords"] }],
    };
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      status: "Vetoed",
      layers: {
        bill_says: [], interpretation: [], expected_effect: [],
        who_it_affects: [{ origin: "sunshine_ledger_ai", current: version, earlier_versions: [] }],
      },
    });
    await renderBillPage();
    expect(screen.getByRole("heading", { name: "Who it affects" })).toBeInTheDocument();
    expect(screen.getByText(/Would have applied to/)).toBeInTheDocument();
    expect(screen.getByText(/Must file a yearly report/)).toBeInTheDocument();
  });

  it("shows the who-it-affects claim when present, distinct from what-it-does", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      claims: [
        {
          id: "c1",
          claim_type: "who_it_affects",
          claim_text: "Residents of Example County.",
          generated_by: "llm:llama3.1",
          source_count: 1,
          sources: [],
        },
      ],
    });
    await renderBillPage();

    expect(screen.getByText("Who it affects")).toBeInTheDocument();
    expect(screen.getByText("Residents of Example County.")).toBeInTheDocument();
  });

  it("labels co-sponsors distinctly from the primary sponsor", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      sponsors: [
        { entity_id: "p1", name: "Jane Smith", relationship_type: "sponsor" },
        { entity_id: "p2", name: "John Doe", relationship_type: "co_sponsor" },
      ],
    });
    await renderBillPage();

    expect(screen.getByRole("link", { name: "Jane Smith" })).toHaveAttribute("href", "/people/p1");
    expect(screen.getByText(/\(co-sponsor\)/)).toBeInTheDocument();
  });

  it("lists committee sponsors separately from legislators", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      sponsors: [
        { entity_id: "c1", name: "Commerce Committee", relationship_type: "sponsor", is_committee: true },
        { entity_id: "c2", name: "Housing Subcommittee", relationship_type: "sponsor", is_committee: true },
        { entity_id: "p1", name: "Mike Redondo", relationship_type: "sponsor" },
      ],
    });
    await renderBillPage();

    expect(screen.getByRole("link", { name: "Mike Redondo" })).toHaveAttribute("href", "/people/p1");
    expect(screen.queryByRole("link", { name: "Commerce Committee" })).not.toBeInTheDocument();
    expect(screen.getByText("Committee sponsors:")).toBeInTheDocument();
    expect(screen.getByText("Commerce Committee")).toBeInTheDocument();
    expect(screen.getByText(/produced this version of the bill/)).toBeInTheDocument();
  });

  it("de-duplicates sources shared across multiple claims", async () => {
    const sharedSource = {
      id: "s1",
      url: "https://example.com/source",
      publisher: "Example Times",
      source_type: "legiscan_bill",
      retrieved_at: "2026-02-01T00:00:00Z",
    };
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      claims: [
        { id: "c1", claim_type: "what_it_does", claim_text: "x", generated_by: "llm:x", source_count: 1, sources: [sharedSource] },
        { id: "c2", claim_type: "who_it_affects", claim_text: "y", generated_by: "llm:x", source_count: 1, sources: [sharedSource] },
      ],
    });
    await renderBillPage();

    expect(screen.getAllByText("Example Times")).toHaveLength(1);
  });

  it("shows the AI disclosure with deduplicated model names, but only for LLM-generated claims", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      claims: [
        { id: "c1", claim_type: "what_it_does", claim_text: "x", generated_by: "llm:llama3.1", source_count: 0, sources: [] },
        { id: "c2", claim_type: "who_it_affects", claim_text: "y", generated_by: "llm:llama3.1", source_count: 0, sources: [] },
      ],
    });
    await renderBillPage();

    expect(screen.getByText(/written by an AI model/i)).toBeInTheDocument();
    expect(screen.getAllByText(/llama3\.1/)).toHaveLength(1);
  });

  it("says when the summary was rewritten and approved by a person", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      claims: [
        { id: "c1", claim_type: "what_it_does", claim_text: "x", generated_by: "manual_review", source_count: 0, sources: [] },
      ],
    });
    await renderBillPage();

    expect(screen.getByText(/checked against the bill and approved by a person/i)).toBeInTheDocument();
  });

  it("does not show the AI disclosure when every claim was manually reviewed", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      claims: [
        { id: "c1", claim_type: "what_it_does", claim_text: "x", generated_by: "manual_review", source_count: 0, sources: [] },
      ],
    });
    await renderBillPage();

    expect(screen.queryByText(/written by an AI model/i)).not.toBeInTheDocument();
  });

  it("shows roll-call vote tallies and individual votes, with a no-scoring caveat", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      votes: [
        {
          id: "v1",
          roll_call_id: "1644238",
          chamber: "H",
          description: "House: Third Reading RCS#549",
          date: "2026-02-25",
          yea: 82,
          nay: 30,
          nv: 5,
          absent: 0,
          total: 117,
          passed: true,
          source_url: "https://legiscan.com/FL/rollcall/H0033/id/1644238",
          votes: [{ person_entity_id: "p1", person_name: "Jane Smith", vote: "Yea" }],
        },
      ],
    });
    await renderBillPage();

    expect(screen.getByText("House: Third Reading RCS#549")).toBeInTheDocument();
    expect(screen.getByText(/passed 82-30/i)).toBeInTheDocument();
    expect(screen.getByText(/not a score, and not a claim/i)).toBeInTheDocument();

    expect(screen.getByRole("link", { name: "Jane Smith" })).toHaveAttribute("href", "/people/p1");
    expect(screen.getByRole("link", { name: /view roll call/i })).toHaveAttribute(
      "href",
      "https://legiscan.com/FL/rollcall/H0033/id/1644238",
    );
  });

  it("keeps the Votes heading with an empty-state note when there are no roll calls", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce(baseBill);
    await renderBillPage();
    expect(screen.getByRole("heading", { name: "Votes" })).toBeInTheDocument();
    expect(screen.queryByText(/Plain vote tallies/)).not.toBeInTheDocument();
  });

  it("shows the amendment history when present", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      amendments: [
        {
          id: "a1",
          amendment_id: 111,
          date: "2026-02-10",
          chamber: "House",
          adopted: true,
          description: "Strikes section 2",
          amendment_text: null,
        },
      ],
    });
    await renderBillPage();

    expect(screen.getByText("Amendment history")).toBeInTheDocument();
    expect(screen.getByText(/Amendment filed 2026-02-10 in House — adopted/)).toBeInTheDocument();
  });

  it("keeps the amendment heading with an empty-state note when there are none", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce(baseBill);
    await renderBillPage();
    expect(screen.getByRole("heading", { name: "Amendment history" })).toBeInTheDocument();
    expect(screen.queryByText(/Amendment filed/)).not.toBeInTheDocument();
  });

  it("shows a 'View changes' diff toggle when both amendment text and full bill text are present", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      full_text: "The original bill text.",
      amendments: [
        {
          id: "a1",
          amendment_id: 111,
          date: "2026-02-10",
          chamber: "House",
          adopted: true,
          description: "Strikes section 2",
          amendment_text: "The amended bill text.",
        },
      ],
    });
    await renderBillPage();

    expect(screen.getByRole("button", { name: "View changes" })).toBeInTheDocument();
  });

  it("does not show a diff toggle when the amendment has no fetched text yet", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      full_text: "The original bill text.",
      amendments: [
        {
          id: "a1",
          amendment_id: 111,
          date: "2026-02-10",
          chamber: "House",
          adopted: true,
          description: "Strikes section 2",
          amendment_text: null,
        },
      ],
    });
    await renderBillPage();

    expect(screen.queryByRole("button", { name: "View changes" })).not.toBeInTheDocument();
  });

  it("shows news mentions with the unscored caveat when present", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      news: [{ id: "n1", title: "Local paper covers the bill", url: "https://example.com/news", publisher: "The Paper", published_date: "2026-02-01" }],
    });
    await renderBillPage();

    expect(screen.getByText("Local paper covers the bill")).toBeInTheDocument();
    expect(screen.getByText(/not a claim about the bill/i)).toBeInTheDocument();
  });

  it("shows the full bill text collapsed behind a details toggle when present", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      full_text: "Section 1. This act shall be known as the Test Act.",
    });
    await renderBillPage();

    expect(screen.getByText("Full bill text")).toBeInTheDocument();
    expect(screen.getByText(/Section 1\. This act shall be known as/)).toBeInTheDocument();
  });

  it("renders change markers in the full bill text as <del>/<ins>, labelled for screen readers", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({
      ...baseBill,
      full_text: "Section 1. An [deleted: No] agency or [added: a] state official.",
    });
    const { container } = await renderBillPageWithContainer();

    const del = container.querySelector("del");
    const ins = container.querySelector("ins");
    expect(del).not.toBeNull();
    expect(ins).not.toBeNull();
    expect(del).toHaveTextContent("No");
    expect(ins).toHaveTextContent("a");
    // Not colour-only: a title and visually-hidden label say what changed.
    expect(del).toHaveAttribute("title", "removed");
    expect(ins).toHaveAttribute("title", "added");
    expect(del?.querySelector(".sr-only")).toHaveTextContent("removed");
    expect(ins?.querySelector(".sr-only")).toHaveTextContent("added");
    // The raw bracket syntax is not shown as visible text.
    expect(screen.queryByText(/\[deleted: No\]/)).not.toBeInTheDocument();
  });

  it("does not render a full bill text section when absent", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce(baseBill);
    await renderBillPage();
    expect(screen.queryByText("Full bill text")).not.toBeInTheDocument();
  });
});

describe("BillPage generateMetadata", () => {
  beforeEach(() => {
    vi.mocked(serverApi.getBill).mockReset();
  });

  it("falls back to a not-found title when the bill doesn't exist", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce(null);
    const metadata = await generateMetadata({ params: Promise.resolve({ id: "missing" }) });
    expect(metadata.title).toBe("Bill not found — Sunshine Ledger");
  });

  it("builds a title and description from the bill's plain-language summary", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce(baseBill);
    const metadata = await generateMetadata({ params: Promise.resolve({ id: "bill-1" }) });

    expect(metadata.title).toBe("HB 123 — FL | Sunshine Ledger");
    expect(metadata.description).toBe("This bill does a thing.");
  });
});

describe("BillPage data source note", () => {
  const legiscanStatus = {
    key: "legiscan",
    label: "Florida Legislature (via LegiScan)",
    jurisdiction: "FL",
    schedule: "Nightly",
    note: "",
    last_checked_at: "2026-09-26T08:00:04Z",
    stale: false,
    bill_count: 1930,
    bills_with_text: 1930,
  };

  beforeEach(() => {
    vi.mocked(serverApi.getBill).mockReset();
    vi.mocked(serverApi.getSourceStatus).mockReset();
  });

  it("names the source and when it was last checked", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({ ...baseBill, source_system: "legiscan" });
    vi.mocked(serverApi.getSourceStatus).mockResolvedValueOnce([legiscanStatus]);
    await renderBillPage();

    expect(screen.getByText(/Source: Florida Legislature \(via LegiScan\) · last checked Sep 26/)).toBeInTheDocument();
    expect(screen.queryByText(/may be out of date/)).not.toBeInTheDocument();
  });

  it("flags a stale source", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({ ...baseBill, source_system: "legiscan" });
    vi.mocked(serverApi.getSourceStatus).mockResolvedValueOnce([{ ...legiscanStatus, stale: true }]);
    await renderBillPage();

    expect(screen.getByText(/may be out of date/)).toBeInTheDocument();
  });

  it("explains missing full text on Miami items and survives no status", async () => {
    vi.mocked(serverApi.getBill).mockResolvedValueOnce({ ...baseBill, source_system: "iqm2" });
    vi.mocked(serverApi.getSourceStatus).mockResolvedValueOnce(null);
    await renderBillPage();

    expect(screen.getByText(/Full text isn't available for Miami items/)).toBeInTheDocument();
    expect(screen.queryByText(/^Source:/)).not.toBeInTheDocument();
  });
});
