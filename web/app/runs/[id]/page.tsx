import { notFound } from "next/navigation";
import { cachedReductions, getRun } from "@/lib/data";
import { ReviewScreen } from "@/components/ReviewScreen";

export const dynamic = "force-dynamic";

export default async function RunPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const run = await getRun(id);
  if (!run) notFound();
  return <ReviewScreen run={run} initialReductions={await cachedReductions(id)} />;
}
