"use client";

import { useState } from "react";

import { fetchStatutes, type StatuteVersion } from "@/lib/api";
import { t } from "@/lib/i18n";

const ACTIONS = {
  amended: "statutes.amended",
  created: "statutes.created",
  reenacted: "statutes.reenacted",
  repealed: "statutes.repealed",
} as const;

function Version({ title, text }: { title: string; text: string }) {
  return (
    <div>
      <h4 className="text-xs font-semibold text-ledger-900">{title}</h4>
      <p className="mt-1 whitespace-pre-line rounded border border-slate-200 bg-slate-50 p-2 text-xs leading-relaxed text-slate-700">
        {text || t("statutes.nothing")}
      </p>
    </div>
  );
}

/** Each statute the bill changes, as it read and as it would read. Fetched when opened. */
export default function StatuteVersions({ entityId, count }: { entityId: string; count: number }) {
  const [items, setItems] = useState<StatuteVersion[] | null>(null);
  const [failed, setFailed] = useState(false);
  if (count === 0) return null;

  return (
    <section className="mt-4">
      <details
        onToggle={(e) => {
          if (!(e.currentTarget as HTMLDetailsElement).open || items !== null) return;
          setFailed(false);
          fetchStatutes(entityId).then(setItems).catch(() => setFailed(true));
        }}
      >
        <summary className="cursor-pointer text-sm font-semibold text-ledger-900">
          {t("statutes.heading")} ({count})
        </summary>
        <p className="mt-1 text-[11px] text-slate-500">{t("statutes.note")}</p>
        {failed && <p className="mt-1 text-xs text-red-700">{t("compare.loadError")}</p>}
        {(items ?? []).map((s) => (
          <article key={s.bill_section} className="mt-3">
            <h3 className="text-sm font-medium text-ledger-900">
              s. {s.statute}: {t(ACTIONS[s.action])} <span className="text-slate-500">({t("statutes.billSection", { n: s.bill_section })})</span>
            </h3>
            <a href={s.url} target="_blank" rel="noreferrer" className="text-xs text-sunshine-700 underline">
              {t("statutes.official")}
            </a>
            {s.action !== "repealed" && (
              <div className="mt-1 grid gap-2 md:grid-cols-2">
                <Version title={t("statutes.before")} text={s.before} />
                <Version title={t("statutes.after")} text={s.after} />
              </div>
            )}
          </article>
        ))}
      </details>
    </section>
  );
}
