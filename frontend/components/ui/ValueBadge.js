"use client";

// One rendering per value, from lib/badges.json: categories as VIA Chips in colour
// groups, states as semantic VIA Badges. An unmapped value renders as a neutral status badge.
// A VIA Chip is a tag in a collection, so each one sits in its own labelled ChipGroup.
import { Badge } from "@via-ds/components/badge";
import { Chip, ChipGroup } from "@via-ds/components/chip";
import MAP from "@/lib/badges.json";

export default function ValueBadge({ category, value, label }) {
  const text = label ?? String(value ?? "unknown").replaceAll("_", " ");
  // registry values use "_" or "-" (derive_only); the map is keyed either way
  const pick = (table) => table?.[value] ?? table?.[String(value).replaceAll("_", "-")] ?? table?.[String(value).replaceAll("-", "_")];
  const chip = pick(MAP.chip[category]);
  if (chip) {
    return (
      // One chip per group, so its id is constant: React Aria forbids changing an item's id, and a value that
      // changes in place (client-side navigation, a refresh) would otherwise crash. The key gives a new value a
      // fresh group.
      <ChipGroup key={`${category}:${value}`} aria-label={category} size="small" style={{ display: "inline-flex" }} data-value={`${category}:${value}`}>
        <Chip id="value" variant={chip} textValue={text}>
          {text}
        </Chip>
      </ChipGroup>
    );
  }
  const variant = pick(MAP.badge[category]) || "status";
  return (
    <Badge variant={variant} data-value={`${category}:${value}`}>
      {text}
    </Badge>
  );
}
