import { t } from "@/lib/i18n";
import type { LayerBlock, LayerItem } from "@/lib/types";
import { billTextLabel, formatDate, reviewLabel } from "@/lib/layers";
import { applicability, passedDeadline } from "@/lib/billStatus";
import { FlagThis } from "@/components/ChallengeForm";
import { AccountabilityNotes } from "@/components/Accountability";
import { forTarget, type Accountability } from "@/lib/accountability";

/** The bill's sentence, preceded by the plain-language restatement only
 *  when that says something different (models often copy the sentence). */
function clause(text: string, quote: string) {
  const same = text.replace(/\W+/g, " ").trim().toLowerCase() === quote.replace(/\W+/g, " ").trim().toLowerCase();
  return same ? <q className="italic">{quote}</q> : <>{text} — <q className="italic">{quote}</q></>;
}

/** Who the bill directly applies to, group by group: what changes, the
 *  provision that changes it, and the conditions and exceptions the bill
 *  states. Rules: Data Model v1, "Scope and Affected Population".
 *
 *  The verb ("Would apply to" ... "Applies to") comes from the bill's status
 *  now, not from when the block was generated, so it can't go stale. A group
 *  may appear more than once (different roles); there is deliberately no
 *  overall verdict. Server-rendered, no interactivity. */

type Props = {
  billEntityId: string;
  block: LayerBlock;
  status: string | null | undefined;
  effective: { when: string; has_exceptions: boolean } | null | undefined;
  accountability?: Accountability;
};

const KIND_KEYS = {
  obligation: "who.kind.obligation",
  permission: "who.kind.permission",
  eligibility: "who.kind.eligibility",
  protection: "who.kind.protection",
  cost: "who.kind.cost",
  service: "who.kind.service",
  prohibition: "who.kind.prohibition",
  other: "who.kind.misc",
} as const;

// The rest of a long list folds behind "Show N more" (R9): nothing is cut.
const SHOWN = 6;
// A fold this long is grouped by the section each entry comes from (bills
// keep up to 60 entries since 2026-11-27), in the order the sections first appear.
const GROUP_AT = 6;

function bySection(items: LayerItem[]): { section: string | null; items: { item: LayerItem; at: number }[] }[] {
  const groups = new Map<string | null, { item: LayerItem; at: number }[]>();
  items.forEach((item, i) => {
    const key = item.section_ref || null;
    groups.set(key, [...(groups.get(key) ?? []), { item, at: SHOWN + i }]);
  });
  const named = [...groups].filter(([k]) => k !== null);
  const other = groups.get(null);
  return [...named.map(([section, g]) => ({ section, items: g })), ...(other ? [{ section: null, items: other }] : [])];
}

export default function WhoItAffects({ billEntityId, block, status, effective, accountability }: Props) {
  const version = block.current;
  const { verb, note } = applicability(status, effective);
  const entry = (item: LayerItem, i: number) => (
    <li key={i}>
      <p>
        <span className="text-slate-500">{verb} </span>
        <span className="font-medium text-ledger-900">{item.group}</span>: {item.text}
        {item.change_kind && (
          <span className="ml-1.5 rounded bg-slate-100 px-1.5 text-xs text-slate-600">
            {t(KIND_KEYS[item.change_kind as keyof typeof KIND_KEYS] ?? KIND_KEYS.other)}
          </span>
        )}
        {passedDeadline(item.text) && (
          <span className="ml-1.5 rounded bg-amber-100 px-1.5 text-xs text-amber-900">
            {t("who.deadlinePassed", { date: passedDeadline(item.text)! })}
          </span>
        )}
        {item.restates_existing_law && (
          <span className="ml-1.5 rounded border border-slate-200 px-1.5 text-xs text-slate-500">
            {t("who.existingLaw")}
          </span>
        )}
      </p>
      {item.quote && (
        <p className="mt-0.5 text-xs text-slate-500">
          {t("who.why")}<q className="italic">{item.quote}</q>
          {(item.section_ref || item.statute_ref) && <> ({[item.section_ref, item.statute_ref].filter(Boolean).join(", ")})</>}
        </p>
      )}
      {(item.also_in ?? []).map((a, j) => (
        <p key={`a${j}`} className="mt-0.5 text-xs text-slate-500">
          {t("who.sameRule")}<q className="italic">{a.quote}</q>
          {(a.section_ref || a.statute_ref) && <> ({[a.section_ref, a.statute_ref].filter(Boolean).join(", ")})</>}
        </p>
      ))}
      {(item.conditions ?? []).map((c, j) => (
        <p key={`c${j}`} className="mt-0.5 text-xs text-slate-500">
          {t("who.condition")}{clause(c.text, c.quote)}
        </p>
      ))}
      {(item.exceptions ?? []).map((x, j) => (
        <p key={`x${j}`} className="mt-0.5 text-xs text-slate-500">
          {t("who.exception")}{clause(x.text, x.quote)}
        </p>
      ))}
    </li>
  );

  return (
    <section aria-labelledby="who-it-affects" className="mt-5">
      <h2 id="who-it-affects" className="text-sm font-semibold text-ledger-900">{t("bill.whoItAffects")}</h2>
      <p className="text-xs text-slate-500">
        {t("who.intro")}
      </p>
      <div className="mt-3 rounded border border-slate-200 p-3">
        <h3 className="text-xs font-medium">
          <span className="rounded bg-sunshine-100 px-1.5 py-0.5 text-sunshine-800">{t("who.badge")}</span>
          {reviewLabel("sunshine_ledger_ai", version) && (
            <span className={`ml-1.5 ${version.review_status === "reviewed" ? "text-ledger-900" : "text-slate-500"}`}>
              · {reviewLabel("sunshine_ledger_ai", version)}
            </span>
          )}
        </h3>
        {accountability && (
          <AccountabilityNotes
            items={forTarget(accountability, "bill_layer", [version.id, ...block.earlier_versions.map((v) => v.id)])}
          />
        )}
        {version.evidence_state === "insufficient_evidence" ? (
          <p className="mt-1 text-sm text-slate-600">
            <span className="font-medium">{t("who.insufficient")}</span> — {version.scope_note}
          </p>
        ) : (
          <>
            {note && <p className="mt-1 text-xs text-slate-500">{note === "if enacted" ? t("who.onlyIfEnacted") : note}</p>}
            <ul className="mt-1 space-y-3 text-sm leading-relaxed text-slate-700">
              {version.items.slice(0, SHOWN).map((item, i) => entry(item, i))}
            </ul>
            {version.items.length > SHOWN && (
              <details className="mt-3">
                <summary className="cursor-pointer text-xs text-slate-600 underline">
                  {t(version.items.length - SHOWN >= GROUP_AT ? "who.showMoreBySection" : "who.showMore", { count: version.items.length - SHOWN })}
                </summary>
                {version.items.length - SHOWN >= GROUP_AT ? (
                  bySection(version.items.slice(SHOWN)).map((g) => (
                    <div key={g.section ?? "other"} className="mt-3">
                      <h4 className="text-xs font-semibold text-slate-600">
                        {t("who.sectionGroup", { section: g.section ?? t("who.otherProvisions"), count: g.items.length })}
                      </h4>
                      <ul className="mt-1 space-y-3 text-sm leading-relaxed text-slate-700">
                        {g.items.map(({ item, at }) => entry(item, at))}
                      </ul>
                    </div>
                  ))
                ) : (
                  <ul className="mt-2 space-y-3 text-sm leading-relaxed text-slate-700">
                    {version.items.slice(SHOWN).map((item, i) => entry(item, SHOWN + i))}
                  </ul>
                )}
              </details>
            )}
            <p className="mt-2 text-[11px] text-slate-500">
              {t("who.verified")}
            </p>
            {version.scope_note !== "Bill text" && (
              <p className="mt-1 text-[11px] text-slate-500">
                {version.scope_note.startsWith("Sections ") ? t("who.drawnFrom", { scope: version.scope_note }) : version.scope_note}
              </p>
            )}
          </>
        )}
        {version.sources.length > 0 && (
          <p className="mt-2 text-[11px] text-slate-500">
            {t("who.source")}
            {version.sources.map((s, i) => (
              <span key={s.id}>
                {i > 0 && "; "}
                {s.url ? (
                  <a href={s.url} className="underline hover:text-slate-700">
                    {billTextLabel(s)}
                  </a>
                ) : (
                  billTextLabel(s)
                )}
              </span>
            ))}
          </p>
        )}
        <p className="mt-1 text-[11px] text-slate-500">
          {t("who.footer", {
            model: version.generated_by.replace(/^llm:/, t("who.model")),
            method: version.method_version,
            date: formatDate(version.created_at),
          })}
          {block.earlier_versions.length > 0 && t("who.earlier", { count: block.earlier_versions.length })}
        </p>
        <FlagThis
          billEntityId={billEntityId}
          target={{ object_type: "bill_layer", object_id: version.id, object_version: version.version }}
          label={t("who.flagBlock")}
        />
      </div>
    </section>
  );
}
