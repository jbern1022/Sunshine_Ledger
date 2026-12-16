"use client";

import { createContext, useContext, type ReactNode } from "react";

/** The bill's full text, sent to the browser once and shared by every component that compares against it.
 *
 *  A server component writes each prop it passes to a client component into the page. Passing the text to
 *  every AmendmentDiff wrote it once per amendment: for the state budget (1.6 MB, about 200 amendments)
 *  that was over 300 MB for one page, which ran the frontend out of memory (2026-12-16).
 */
const BillText = createContext("");

export function BillTextProvider({ text, children }: { text: string; children: ReactNode }) {
  return <BillText.Provider value={text}>{children}</BillText.Provider>;
}

export const useBillText = () => useContext(BillText);
