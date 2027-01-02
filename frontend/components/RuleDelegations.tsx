import { t } from "@/lib/i18n";
import type { BillDetail } from "@/lib/types";

/** What the bill leaves for an agency to decide later, in the bill's own words. */
export default function RuleDelegations({ items }: { items: NonNullable<BillDetail["rule_delegations"]> }) {
  if (items.length === 0) return null;
  return (
    <section id="agency-rules" className="mt-4 scroll-mt-4">
      <details>
        <summary className="cursor-pointer text-sm font-semibold text-ledger-900">
          {t("bill.rules.heading")} ({items.length})
        </summary>
        <p className="mt-1 text-[11px] text-slate-500">{t("bill.rules.note")}</p>
        <ul className="mt-1 space-y-2 text-sm text-slate-700">
          {items.map((d, i) => (
            <li key={i}>
              <span className="font-medium text-ledger-900">
                {d.agency ? t("bill.rules.to", { agency: d.agency }) : t("bill.rules.toUnnamed")}
              </span>
              {d.modal === "may" ? t("bill.rules.optional") : t("bill.rules.required")}
              <q className="block text-xs text-slate-600">{d.quote}</q>
            </li>
          ))}
        </ul>
      </details>
    </section>
  );
}
