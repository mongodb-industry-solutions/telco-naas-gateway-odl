"use client";

// The top bar's Build notes switch: off by default; `?notes=on|off` in a link sets it.
import { useEffect } from "react";
import { Switch } from "@via-ds/components/switch";
import { setBuildNotes, useBuildNotes } from "@/lib/buildNotes";

export default function BuildNotesToggle() {
  const on = useBuildNotes();
  useEffect(() => {
    const asked = new URLSearchParams(window.location.search).get("notes");
    if (asked === "on" || asked === "off") setBuildNotes(asked === "on");
  }, []);
  return (
    <Switch size="small" isSelected={on} onChange={setBuildNotes} id="build-notes-toggle">
      Build notes
    </Switch>
  );
}
