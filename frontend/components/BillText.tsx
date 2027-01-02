"use client";

import { createContext, useContext, useMemo, type ReactNode } from "react";

import { fetchText } from "@/lib/api";

/** The bill's full text, shared by every component that compares against it.
 *
 *  A server component writes each prop it passes to a client component into the page. Passing the text to
 *  every AmendmentDiff wrote it once per amendment: for the state budget (1.6 MB, about 200 amendments)
 *  that was over 300 MB for one page, which ran the frontend out of memory (2026-12-16). Large bills now
 *  send no text at all (`text` omitted): it is fetched once, the first time a reader asks for it.
 */
const BillText = createContext<() => Promise<string>>(async () => "");

export function BillTextProvider({ text, entityId, children }: { text?: string; entityId?: string; children: ReactNode }) {
  const load = useMemo(() => {
    let pending: Promise<string> | null = null;
    return () => {
      if (text !== undefined) return Promise.resolve(text);
      pending ??= fetchText(`/bills/${entityId}/text`).catch((error) => {
        pending = null; // let the next click try again
        throw error;
      });
      return pending;
    };
  }, [text, entityId]);
  return <BillText.Provider value={load}>{children}</BillText.Provider>;
}

export const useLoadBillText = () => useContext(BillText);
