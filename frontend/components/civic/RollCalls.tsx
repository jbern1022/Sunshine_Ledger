import Link from "next/link";
import { voteChanges } from "@/lib/civic";
import { partyName, seat, type Seat } from "@/lib/civicVoters";
import { t } from "@/lib/i18n";
import { formatDate } from "@/lib/layers";
import type { RollCallOut } from "@/lib/types";

const ORDER = ["Nay", "Yea"];
const wayName = (vote: string) =>
  vote === "Nay" ? t("civic.votes.no") : vote === "Yea" ? t("civic.votes.yes") : vote === "NV" ? t("civic.roll.nv") : vote;

/** Every roll call with who voted which way, their party and where they are
 *  from. No leaving the page; the source is linked for checking. */
export default function RollCalls({ votes, people }: { votes: RollCallOut[]; people: Record<string, Seat> }) {
  if (votes.length === 0) return null;
  // Members whose floor vote moved, so the later list can say what they did before.
  const before = new Map<string, string>();
  for (const change of voteChanges(votes)) {
    const first = new Map(change.first.votes.map((v) => [v.person_entity_id, v.vote]));
    for (const v of change.last.votes) {
      const was = first.get(v.person_entity_id);
      if (was && was !== v.vote) {
        before.set(`${change.last.id}:${v.person_entity_id}`, t("civic.roll.was", { vote: wayName(was), date: formatDate(change.first.date) }));
      }
    }
  }
  const newestLast = [...votes].sort((a, b) => a.date.localeCompare(b.date));
  return (
    <section aria-labelledby="civic-rolls" className="mt-6">
      <h2 id="civic-rolls" className="text-base font-bold text-ledger-900">{t("civic.roll.title")}</h2>
      <p className="text-xs text-slate-500">{t("civic.roll.note")}</p>
      {newestLast.map((v) => {
        const ways = Array.from(new Set(v.votes.map((x) => x.vote))).sort(
          (a, b) => (ORDER.indexOf(a) + 1 || 9) - (ORDER.indexOf(b) + 1 || 9),
        );
        return (
          <details key={v.id} className="mt-2 rounded-md border border-slate-200 px-3">
            <summary className="cursor-pointer py-3 text-sm font-medium text-ledger-900">
              {v.description.replace(/\s*RCS#\d+$/, "")}, {formatDate(v.date)}: {v.yea}–{v.nay}
            </summary>
            {ways.map((way) => {
              const cast = v.votes.filter((x) => x.vote === way).sort((a, b) => a.person_name.localeCompare(b.person_name));
              const tally = new Map<string, number>();
              for (const x of cast) {
                const party = partyName(people[x.person_entity_id]?.party);
                tally.set(party, (tally.get(party) ?? 0) + 1);
              }
              return (
                <div key={way} className="mb-3">
                  <h3 className="text-sm font-semibold text-ledger-900">{wayName(way)} ({cast.length})</h3>
                  <p className="text-xs text-slate-600">
                    {[...tally].sort((a, b) => b[1] - a[1]).map(([party, n]) => `${party}: ${n}`).join(", ")}
                  </p>
                  <ul className="mt-1 grid gap-x-4 sm:grid-cols-2">
                    {cast.map((x) => (
                      <li key={x.person_entity_id} className="border-t border-slate-100 py-1.5 text-sm">
                        <Link className="font-medium text-sunshine-700 underline" href={`/people/${x.person_entity_id}`}>{x.person_name}</Link>
                        <div className="text-xs text-slate-600">{seat(people[x.person_entity_id], v.chamber)}</div>
                        {before.has(`${v.id}:${x.person_entity_id}`) && (
                          <div className="text-xs font-medium text-ledger-900">{before.get(`${v.id}:${x.person_entity_id}`)}</div>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              );
            })}
            {v.source_url && (
              <p className="pb-3 text-xs">
                <a className="text-sunshine-700 underline" href={v.source_url} target="_blank" rel="noreferrer">{t("civic.roll.source")}</a>
              </p>
            )}
          </details>
        );
      })}
    </section>
  );
}
