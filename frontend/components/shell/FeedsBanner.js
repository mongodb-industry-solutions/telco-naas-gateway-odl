"use client";

// The top bar's banner while a source feed is paused: which feed, since when, and when it resumes by
// itself. Every page shows it, so a paused feed is never a surprise on another screen.
import { Badge } from "@via-ds/components/badge";
import { hhmm, useFeeds } from "@/lib/feeds";

export default function FeedsBanner() {
  const state = useFeeds();
  const paused = Object.values(state?.feeds || {}).filter((f) => f.paused);
  if (!paused.length) return null;
  return (
    <div id="feeds-banner" role="status">
      {paused.map((f) => (
        <Badge key={f.feed} variant="warning" data-feed={f.feed}>
          {f.label} paused since {hhmm(f.paused_at)} · resumes automatically at {hhmm(f.resume_at)}
        </Badge>
      ))}
    </div>
  );
}
