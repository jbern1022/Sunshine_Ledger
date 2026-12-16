import { describe, it, expect, vi } from "vitest";
import { isValidElement } from "react";
import BillPage from "./page";

const FULL_TEXT = "THE GENERAL APPROPRIATIONS ACT ".repeat(100);

vi.mock("@/lib/server-api", () => ({
  getSourceStatus: vi.fn(async () => null),
  getFloridaPlaces: vi.fn(async () => null),
  getBill: vi.fn(async () => ({
    entity_id: "b1",
    bill_number: "H5001",
    name: "Appropriations",
    source_system: "legiscan",
    jurisdiction_name: "FL",
    full_text: FULL_TEXT,
    claims: [],
    sponsors: [],
    votes: [],
    news: [],
    tags: [],
    actions: [],
    amendments: Array.from({ length: 50 }, (_, i) => ({ id: `a${i}`, amendment_text: `Amendment ${i}`, adopted: false })),
  })),
}));

/** How often a string appears among the props of an element tree. Every appearance in a prop handed to a
 *  client component is written into the page again. */
function occurrences(node: unknown, needle: string): number {
  if (node === needle) return 1;
  if (Array.isArray(node)) return node.reduce<number>((n, child) => n + occurrences(child, needle), 0);
  if (isValidElement(node)) return occurrences(Object.values(node.props as object), needle);
  return 0;
}

/** The order in which an element tree mentions things. */
function textOf(node: unknown): string {
  if (typeof node === "string") return node + " ";
  if (Array.isArray(node)) return node.map(textOf).join("");
  if (isValidElement(node)) {
    const name = typeof node.type === "function" ? node.type.name : "";
    return `<${name}> ` + textOf(Object.values(node.props as object));
  }
  return "";
}

describe("BillPage", () => {
  it("says what the bill does before the quoted layers", async () => {
    const { getBill } = await import("@/lib/server-api");
    const base = await getBill("b1");
    vi.mocked(getBill).mockResolvedValueOnce({
      ...base!,
      what_it_does: "Plain summary of the law.",
      layers: { bill_says: [{ origin: "bill_text", current: { items: [] }, earlier_versions: [] }] },
    } as never);
    const text = textOf(await BillPage({ params: Promise.resolve({ id: "b1" }) }));
    expect(text.indexOf("Plain summary of the law.")).toBeGreaterThan(-1);
    expect(text.indexOf("Plain summary of the law.")).toBeLessThan(text.indexOf("<BillLayers>"));
  });

  it("does not repeat the bill text once per amendment", async () => {
    const tree = await BillPage({ params: Promise.resolve({ id: "b1" }) });
    // Once for the comparison provider, once for the full-text section.
    expect(occurrences(tree, FULL_TEXT)).toBeLessThanOrEqual(2);
  });
});
