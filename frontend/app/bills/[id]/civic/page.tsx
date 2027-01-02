import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { AccountabilityNotes, CorrectionsSection } from "@/components/Accountability";
import DataState from "@/components/civic/DataState";
import ImpactCard from "@/components/civic/ImpactCard";
import RollCalls from "@/components/civic/RollCalls";
import VoteChange, { chamberName } from "@/components/civic/VoteChange";
import { forTarget } from "@/lib/accountability";
import { effectiveLabel } from "@/lib/billStatus";
import { civicBrief } from "@/lib/civicBrief";
import { committeeVotes, floorVotes, voteChanges } from "@/lib/civic";
import { displayStatus } from "@/lib/displayStatus";
import { formatChecked, sourceForBill } from "@/lib/freshness";
import { t } from "@/lib/i18n";
import { formatDate } from "@/lib/layers";
import { getBill, getLegislators, getSourceStatus } from "@/lib/server-api";

/** Preview of the Civic Hub bill entry (docs/civic-hub/02). Level 1 holds only
 *  official records and text a person reviewed; unreviewed AI drafts never
 *  appear here. Nothing links to this route yet. */
export const metadata: Metadata = { robots: { index: false, follow: false } };

export default async function CivicEntry({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const [bill, statuses, legislators] = await Promise.all([getBill(id), getSourceStatus(), getLegislators()]);
  if (!bill) notFound();
  const status = displayStatus(bill.status, bill.last_action);
  const source = sourceForBill(statuses, bill.source_system, bill.jurisdiction_name);
  const summary = bill.claims.find((c) => c.claim_type === "what_it_does");
  const reviewed = summary?.generated_by === "manual_review" ? bill.what_it_does : null;
  const people = bill.sponsors.filter((s) => !s.is_committee);
  const sponsors = people.filter((s) => s.relationship_type === "sponsor");
  const cosponsors = people.length - sponsors.length;
  const committees = bill.sponsors.filter((s) => s.is_committee).map((s) => s.name);
  const floor = floorVotes(bill.votes);
  const brief = civicBrief(bill.entity_id);
  const changes = voteChanges(bill.votes).slice(0, 3);

  return (
    <article className="mx-auto max-w-4xl">
      <p className="rounded border border-slate-300 bg-slate-50 px-3 py-1.5 text-xs text-slate-600">{t("civic.preview")}</p>
      <header className="mt-4">
        <p className="text-xs font-medium text-slate-500">
          {[bill.bill_number, bill.jurisdiction_name, bill.session].filter(Boolean).join(" · ")}
        </p>
        <h1 className="mt-1 text-2xl font-bold leading-snug text-ledger-900">{brief?.headline ?? bill.name}</h1>
        {brief && <p className="text-xs text-slate-500">{t("civic.brief.official", { title: bill.name })}</p>}
        <p className="mt-2 text-sm text-slate-700">
          <span className="font-medium">{t("bill.status")}</span>
          {status}
          {bill.effective && <> · {effectiveLabel(status)} {bill.effective.when}</>}
        </p>
        <p className="text-xs text-slate-500">{t("civic.checked", { date: formatChecked(source?.last_checked_at ?? null) })}</p>
        {brief ? (
          <div className="mt-4">
            <p className="text-base leading-relaxed text-slate-800">{brief.summary}</p>
            {brief.qualifying && <p className="mt-2 text-sm text-slate-700">{brief.qualifying}</p>}
            <p className="mt-1 text-xs text-slate-500">{t("civic.brief.reviewed", { date: formatDate(brief.reviewed) })}</p>
            {reviewed && summary && (
              <details className="mt-1 text-sm">
                <summary className="cursor-pointer py-2 text-ledger-900 underline">{t("civic.brief.longer")}</summary>
                <p className="leading-relaxed text-slate-800">{reviewed}</p>
                <AccountabilityNotes items={forTarget(bill, "claim", [summary.id])} />
              </details>
            )}
          </div>
        ) : reviewed && summary ? (
          <div className="mt-4">
            <p className="text-xs text-slate-500">{t("bill.summary.reviewed")}</p>
            <p className="mt-1 text-base leading-relaxed text-slate-800">{reviewed}</p>
            <AccountabilityNotes items={forTarget(bill, "claim", [summary.id])} />
          </div>
        ) : (
          <p className="mt-4 text-sm text-slate-600">{t("civic.noSummary")}</p>
        )}
        {bill.full_text_url && (
          <p className="mt-3 text-sm">
            <a className="inline-block py-2 text-sunshine-700 underline" href={bill.full_text_url}>{t("civic.official")}</a>
          </p>
        )}
      </header>

      {!brief?.benefits.length && <DataState section="benefits" state={bill.civic?.sections.benefits} />}
      {!brief?.costs.length && <DataState section="costs" state={bill.civic?.sections.costs} />}

      <div className={`mt-5 grid items-start gap-3 ${brief && brief.benefits.length > 0 ? "md:grid-cols-3" : ""}`}>
      {brief && <ImpactCard id="civic-benefits" title={t("civic.card.benefits")} items={brief.benefits} />}
      {brief && <ImpactCard id="civic-costs" title={t("civic.card.costs")} items={brief.costs} />}
      <section aria-labelledby="civic-push" className="rounded-md border border-slate-300 border-t-4 border-t-slate-800 p-4">
        <h2 id="civic-push" className="text-base font-bold text-ledger-900">{t("civic.push.title")}</h2>
        {sponsors.length > 0 && (
          <p className="mt-2 text-sm">
            <span className="text-slate-500">{t("civic.push.sponsor")}: </span>
            {sponsors.map((s, i) => (
              <span key={s.entity_id}>{i > 0 && ", "}<Link className="text-sunshine-700 underline" href={`/people/${s.entity_id}`}>{s.name}</Link></span>
            ))}
          </p>
        )}
        <DataState section="sponsors" state={bill.civic?.sections.sponsors} />
        {cosponsors > 0 && <p className="text-sm text-slate-700">{t("civic.push.cosponsors", { count: cosponsors })}</p>}
        {committees.length > 0 && <p className="text-sm text-slate-700">{t("civic.push.committeeVersions", { names: committees.join("; ") })}</p>}
        {committeeVotes(bill.votes).length > 0 && (
          <p className="text-sm text-slate-700">{t("civic.push.committees", { count: committeeVotes(bill.votes).length })}</p>
        )}
        {floor.length > 0 && (
          <>
            <p className="mt-2 text-xs font-medium text-slate-500">{t("civic.push.floor")}</p>
            <ul className="text-sm text-slate-800">
              {floor.map((v) => (
                <li key={v.id}><span className="font-semibold">{v.yea}–{v.nay}</span> {chamberName(v.chamber)}, {formatDate(v.date)}</li>
              ))}
            </ul>
          </>
        )}
        <details className="mt-3 text-sm">
          <summary className="cursor-pointer py-2 font-medium text-ledger-900">{t("civic.push.opposed")}</summary>
          {floor.filter((v) => (v.nay ?? 0) > 0).map((v) => (
            <p key={v.id}>{t("civic.push.noVotes", { chamber: chamberName(v.chamber), date: formatDate(v.date), count: v.nay ?? 0 })}</p>
          ))}
        </details>
        <p className="mt-1 text-xs text-slate-500">{t("civic.push.missing")}</p>
      </section>
      </div>

      <DataState section="votes" state={bill.civic?.sections.votes} />
      <VoteChange votes={bill.votes} />
      <RollCalls votes={bill.votes} people={legislators} />

      {changes.length > 0 && (
        <section aria-labelledby="civic-questions" className="mt-6">
          <h2 id="civic-questions" className="text-base font-bold text-ledger-900">{t("civic.question.title")}</h2>
          {changes.map((c) => (
            <div key={c.chamber} className="mt-2 text-sm text-slate-700">
              <h3 className="font-semibold text-ledger-900">
                {t("civic.question.change", { from: formatDate(c.first.date), to: formatDate(c.last.date), chamber: chamberName(c.chamber) })}
              </h3>
              <p>
                {t("civic.question.onRecord")}{" "}
                {t("civic.question.amendments", {
                  count: bill.amendments.filter((a) => a.adopted && a.date >= c.first.date && a.date <= c.last.date).length,
                })}
              </p>
              <p>{t("civic.question.missing")}</p>
            </div>
          ))}
        </section>
      )}

      <CorrectionsSection bill={bill} />

      <p className="mt-6 text-sm">
        <Link className="inline-block py-2 text-sunshine-700 underline" href={`/bills/${bill.entity_id}`}>{t("civic.full")}</Link>
      </p>
    </article>
  );
}
