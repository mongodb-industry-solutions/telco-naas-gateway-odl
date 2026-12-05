// `/studio/{line}`: a draft line opens on its first incomplete step; anything further along opens on Release.
import { redirect } from "next/navigation";
import { backend } from "@/lib/backend";

export default async function LinePage({ params }) {
  const { line } = await params;
  const v = await backend(`/api/studio/line/${encodeURIComponent(line)}`);
  const draft = v.tiers.every((t) => t.status === "draft");
  redirect(`/studio/${v.line}/${draft ? v.missing[0]?.step || "product" : "release"}`);
}
