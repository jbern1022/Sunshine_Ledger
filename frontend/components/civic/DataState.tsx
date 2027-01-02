import { t } from "@/lib/i18n";

const KEYS = {
  not_collected: "civic.state.notCollected",
  not_reviewed: "civic.state.notReviewed",
  unavailable: "civic.state.unavailable",
  none_found: "civic.state.noneFound",
} as const;

/** Why a section is empty, so that a gap never reads as a finding. Says nothing for a filled section. */
export default function DataState({ section, state }: { section: "benefits" | "costs" | "sponsors" | "votes"; state?: string }) {
  if (!state || !(state in KEYS)) return null;
  return (
    <p className="mt-1 text-sm text-slate-600">
      <span className="font-medium">{t(`civic.state.${section}`)}: </span>
      {t(KEYS[state as keyof typeof KEYS])}
    </p>
  );
}
