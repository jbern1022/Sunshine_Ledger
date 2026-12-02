"use client";

import { useEffect, useState } from "react";

import { fetchUsageWeekly } from "@/lib/api";
import type { UsageWeekly as UsageWeeklyData } from "@/lib/types";

/** Weekly activity totals on the methodology page (GET /usage/weekly).
 *  "Source clicks per 100 bill reads" is the number that says whether readers
 *  check the record. Until the totals load, or if counting is off, the page
 *  says so instead of showing zeros. */
export default function UsageWeekly() {
  const [data, setData] = useState<UsageWeeklyData | null | undefined>(undefined);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    fetchUsageWeekly()
      .then(setData)
      .catch(() => setFailed(true));
  }, []);

  if (failed) return <p className="mt-2 text-sm text-slate-600">The weekly totals could not be loaded right now.</p>;
  if (data === undefined) return <p className="mt-2 text-sm text-slate-600">Loading weekly totals…</p>;
  if (data === null || data.weeks.length === 0) {
    return <p className="mt-2 text-sm text-slate-600">No weekly totals are published yet.</p>;
  }

  return (
    <div className="mt-3">
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm text-slate-700">
          <caption className="sr-only">Weekly activity totals, newest week first</caption>
          <thead>
            <tr className="border-b border-slate-200 text-xs text-slate-500">
              <th scope="col" className="py-1 pr-3 font-medium">Week of (Mon–Sun)</th>
              <th scope="col" className="py-1 pr-3 text-right font-medium">Pages viewed</th>
              <th scope="col" className="py-1 pr-3 text-right font-medium">Bill pages read 15 s+</th>
              <th scope="col" className="py-1 pr-3 text-right font-medium">Source clicks</th>
              <th scope="col" className="py-1 text-right font-medium">Source clicks per 100 bill reads</th>
            </tr>
          </thead>
          <tbody>
            {data.weeks.map((w) => (
              <tr key={w.week_start} className="border-b border-slate-100">
                <th scope="row" className="py-1 pr-3 font-normal">
                  {w.week_start}
                  {!w.complete && <span className="ml-1 text-xs text-slate-500">(in progress)</span>}
                </th>
                <td className="py-1 pr-3 text-right tabular-nums">{w.page_views.toLocaleString("en-US")}</td>
                <td className="py-1 pr-3 text-right tabular-nums">{w.bill_reads.toLocaleString("en-US")}</td>
                <td className="py-1 pr-3 text-right tabular-nums">{w.source_clicks.toLocaleString("en-US")}</td>
                <td className="py-1 text-right tabular-nums">
                  {w.source_clicks_per_100_bill_reads === null ? "—" : w.source_clicks_per_100_bill_reads}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data.counting_since && <p className="mt-2 text-xs text-slate-500">Counting since {data.counting_since}.</p>}
    </div>
  );
}
