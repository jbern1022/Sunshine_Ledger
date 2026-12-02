import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import UsageWeekly from "./UsageWeekly";
import * as api from "@/lib/api";

vi.mock("@/lib/api", () => ({ fetchUsageWeekly: vi.fn() }));

const week = (over = {}) => ({
  week_start: "2026-11-23",
  week_end: "2026-11-29",
  complete: true,
  page_views: 1234,
  bill_reads: 8,
  source_clicks: 2,
  page_views_by_kind: { bill: 1000, home: 234 },
  source_clicks_per_100_bill_reads: 25,
  ...over,
});

describe("UsageWeekly", () => {
  it("shows the weekly table with the verify ratio and the counting start", async () => {
    vi.mocked(api.fetchUsageWeekly).mockResolvedValueOnce({ counting_since: "2026-12-01", weeks: [week()] });
    render(<UsageWeekly />);
    expect(await screen.findByRole("table")).toBeInTheDocument();
    expect(screen.getByText("1,234")).toBeInTheDocument();
    expect(screen.getByText("25")).toBeInTheDocument();
    expect(screen.getByText("Counting since 2026-12-01.")).toBeInTheDocument();
  });

  it("marks the current week in progress and shows a dash when there are no bill reads", async () => {
    vi.mocked(api.fetchUsageWeekly).mockResolvedValueOnce({
      counting_since: "2026-12-01",
      weeks: [week({ complete: false, bill_reads: 0, source_clicks_per_100_bill_reads: null })],
    });
    render(<UsageWeekly />);
    expect(await screen.findByText("(in progress)")).toBeInTheDocument();
    expect(screen.getByText("—")).toBeInTheDocument();
  });

  it("says nothing is published when counting is off or there are no weeks", async () => {
    vi.mocked(api.fetchUsageWeekly).mockResolvedValueOnce(null);
    render(<UsageWeekly />);
    expect(await screen.findByText("No weekly totals are published yet.")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("says so when the totals cannot be loaded", async () => {
    vi.mocked(api.fetchUsageWeekly).mockRejectedValueOnce(new Error("boom"));
    render(<UsageWeekly />);
    expect(await screen.findByText(/could not be loaded/)).toBeInTheDocument();
  });
});
