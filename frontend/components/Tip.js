"use client";

// The ⓘ beside a number or state: how the mechanism works and why it rests on MongoDB.
// Text comes from explain.json, generated from services/dashboard/explain.py.
import { InfoSprinkle } from "@via-ds/components/info-sprinkle";
import EXPLAIN from "@/lib/const/explain.json";

export default function Tip({ k }) {
  const text = EXPLAIN[k];
  if (!text) return null;
  return (
    <InfoSprinkle aria-label="How this works">
      <span style={{ display: "block", maxWidth: 360 }}>{text}</span>
    </InfoSprinkle>
  );
}
