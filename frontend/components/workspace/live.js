"use client";

// The live page's one context (AppLive.js provides it): the polled runtime, the last single event, the selected receipt.
// Its own file so the ledger and the right rail read it without importing the provider (no import cycle).
import { createContext, useContext } from "react";

export const Live = createContext(null);

export function useLive() {
  return useContext(Live);
}
