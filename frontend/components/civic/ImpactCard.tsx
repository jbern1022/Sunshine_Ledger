import { t } from "@/lib/i18n";
import type { BriefItem } from "@/lib/civicBrief";

/** One of the top cards. Every item keeps the law's own words one tap away. */
export default function ImpactCard({ id, title, items }: { id: string; title: string; items: BriefItem[] }) {
  if (items.length === 0) return null;
  return (
    <section aria-labelledby={id} className="rounded-md border border-slate-300 border-t-4 border-t-slate-800 p-4">
      <h2 id={id} className="text-base font-bold text-ledger-900">{title}</h2>
      <ul className="mt-1">
        {items.map((item) => (
          <li key={item.text} className="border-b border-slate-100 py-2 last:border-0">
            <p className="text-xs font-medium text-slate-500">{item.label}</p>
            <p className="text-sm text-slate-800">{item.text}</p>
            <details className="text-xs text-slate-600">
              <summary className="cursor-pointer py-1.5 underline">{t("civic.card.evidence")}</summary>
              <blockquote className="border-l-2 border-slate-300 pl-2 italic">{item.quote}</blockquote>
              {item.conditions && <p className="mt-1">{item.conditions}</p>}
            </details>
          </li>
        ))}
      </ul>
    </section>
  );
}
