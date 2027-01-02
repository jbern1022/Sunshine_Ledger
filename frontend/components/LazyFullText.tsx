"use client";

import { useState } from "react";

import MarkedText from "@/components/MarkedText";
import { useLoadBillText } from "@/components/BillText";
import { t } from "@/lib/i18n";

/** The collapsed full text of a large bill, fetched when the reader opens it. */
export default function LazyFullText() {
  const load = useLoadBillText();
  const [text, setText] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  return (
    <details
      onToggle={(e) => {
        if (!(e.currentTarget as HTMLDetailsElement).open || text !== null) return;
        setFailed(false);
        load().then(setText).catch(() => setFailed(true));
      }}
    >
      <summary className="cursor-pointer text-sm font-semibold text-ledger-900">{t("bill.fullText")}</summary>
      {failed && <p className="mt-1 text-xs text-red-700">{t("compare.loadError")}</p>}
      <p className="mt-1 whitespace-pre-line text-xs leading-relaxed text-slate-600">
        {text !== null && <MarkedText text={text} />}
      </p>
    </details>
  );
}
