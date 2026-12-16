import { t } from "@/lib/i18n";
import { formatDate } from "@/lib/layers";
import { floorVotes, voteChanges } from "@/lib/civic";
import type { RollCallOut } from "@/lib/types";

export const chamberName = (c: string | null) => (c === "S" ? t("civic.chamber.S") : t("civic.chamber.H"));

/** Floor votes as bars plus the same numbers in a table, and where first-vote
 *  "no" voters ended up. No party colors; the pattern, not hue, marks "no". */
export default function VoteChange({ votes }: { votes: RollCallOut[] }) {
  const floor = floorVotes(votes);
  if (floor.length === 0) return null;
  const rows = floor.map((v) => {
    const yea = v.yea ?? 0;
    const nay = v.nay ?? 0;
    const other = (v.nv ?? 0) + (v.absent ?? 0);
    return { v, yea, nay, other, total: Math.max(yea + nay + other, 1), label: `${chamberName(v.chamber)}, ${formatDate(v.date)}` };
  });
  const pct = (n: number, total: number) => ({ width: `${(100 * n) / total}%` });
  return (
    <section aria-labelledby="civic-votes" className="mt-6">
      <h2 id="civic-votes" className="text-base font-bold text-ledger-900">{t("civic.votes.title")}</h2>
      <ul aria-hidden="true" className="mt-2 space-y-2">
        {rows.map((r) => (
          <li key={r.v.id}>
            <p className="text-xs text-slate-600">{r.label}: {r.yea}–{r.nay}</p>
            <div className="mt-0.5 flex h-4 w-full overflow-hidden rounded-sm border border-slate-700">
              <span className="bg-slate-800" style={pct(r.yea, r.total)} />
              <span
                className="bg-white"
                style={{ ...pct(r.nay, r.total), backgroundImage: "repeating-linear-gradient(45deg,#1e293b 0 2px,transparent 2px 6px)" }}
              />
              <span className="bg-slate-200" style={pct(r.other, r.total)} />
            </div>
          </li>
        ))}
      </ul>
      <table className="mt-3 w-full text-left text-sm">
        <caption className="text-left text-xs text-slate-500">{t("civic.votes.caption")}</caption>
        <thead>
          <tr className="border-b border-slate-300 text-xs text-slate-600">
            <th scope="col" className="py-1 pr-2 font-medium">{t("civic.votes.vote")}</th>
            <th scope="col" className="py-1 pr-2 font-medium">{t("civic.votes.yes")}</th>
            <th scope="col" className="py-1 pr-2 font-medium">{t("civic.votes.no")}</th>
            <th scope="col" className="py-1 font-medium">{t("civic.votes.notVoting")}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.v.id} className="border-b border-slate-100">
              <th scope="row" className="py-1.5 pr-2 font-normal">
                {r.v.source_url ? <a className="text-sunshine-700 underline" href={r.v.source_url}>{r.label}</a> : r.label}
              </th>
              <td className="py-1.5 pr-2">{r.yea}</td>
              <td className="py-1.5 pr-2">{r.nay}</td>
              <td className="py-1.5">{r.other}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {voteChanges(votes).map((c) => (
        <div key={c.chamber} className="mt-3 text-sm text-slate-800">
          <p>
            {t("civic.votes.followed", {
              total: c.firstNo.total, from: formatDate(c.first.date), to: formatDate(c.last.date),
              yea: c.firstNo.yea, nay: c.firstNo.nay, other: c.firstNo.nv + c.firstNo.absent + c.firstNo.notListed,
            })}
          </p>
          <p className="text-slate-600">{t("civic.votes.yeaToNay", { count: c.yeaToNay })}</p>
        </div>
      ))}
    </section>
  );
}
