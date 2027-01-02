"use client";

import { useEffect, useState } from "react";
import Link from "next/link";

import { fetchSourceStatus } from "@/lib/api";
import { formatChecked, nightlySummary } from "@/lib/freshness";
import { t, tRich } from "@/lib/i18n";
import type { SourceStatus } from "@/lib/types";

// Legistar began refusing every request after the 2026-12-06 run (403, checked
// 2026-12-16). The reason shows only for sources last updated before then, so
// it cannot be pinned on a later failure. Remove once access is back.
const LEGISTAR_REFUSED_AFTER = "2026-12-07";

/** One line under the bill list header: how fresh the bill data is, with a
 *  link to the full source list. If the status can't be fetched it says so
 *  rather than vanishing -- silence would read as "up to date". */
export default function DataFreshness() {
  const [statuses, setStatuses] = useState<SourceStatus[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    fetchSourceStatus()
      .then(setStatuses)
      .catch(() => setFailed(true));
  }, []);

  const link = (
    <Link href="/methodology#data-sources" className="text-sunshine-700 underline hover:text-sunshine-800">
      {t("freshness.link")}
    </Link>
  );

  if (failed) {
    return (
      <p className="mt-1 text-xs text-amber-800" role="status">
        {tRich("freshness.failed", { link })}
      </p>
    );
  }
  if (!statuses) return null; // still loading
  const { lastChecked, stale } = nightlySummary(statuses);

  if (stale.length > 0) {
    // Dozens of cities share one records system; name them on request, not in a wall.
    const legistar = stale.filter((s) => s.key.startsWith("legistar_"));
    const grouped = legistar.length > 1 ? legistar : [];
    const others = stale.filter((s) => !grouped.includes(s));
    const since = grouped.map((s) => s.last_checked_at).filter((d): d is string => !!d).sort()[0] ?? null;
    const known = grouped.every((s) => s.last_checked_at && s.last_checked_at < LEGISTAR_REFUSED_AFTER);
    return (
      <div className="mt-1 text-xs text-amber-800" role="status">
        {grouped.length > 0 && (
          <>
            <p>
              {t("freshness.group", { count: grouped.length, date: formatChecked(since) })}
              {known && <> {t("freshness.legistarRefused")}</>} {link}
            </p>
            <details>
              <summary className="cursor-pointer py-1 underline">{t("freshness.which")}</summary>
              <ul className="columns-2 gap-4">
                {grouped.map((s) => <li key={s.key}>{s.label}</li>)}
              </ul>
            </details>
          </>
        )}
        {others.length > 0 && <p>{tRich("freshness.stale", { sources: others.map((s) => s.label).join(", "), link })}</p>}
      </div>
    );
  }
  if (lastChecked === null) {
    return (
      <p className="mt-1 text-xs text-amber-800" role="status">
        {tRich("freshness.neverChecked", { link })}
      </p>
    );
  }
  return (
    <p className="mt-1 text-xs text-slate-500">
      {tRich("freshness.ok", { date: formatChecked(lastChecked), link })}
    </p>
  );
}
