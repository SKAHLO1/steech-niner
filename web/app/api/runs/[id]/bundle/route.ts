import { NextResponse } from "next/server";
import { promises as fs } from "fs";
import path from "path";
import { DATA, getRun } from "@/lib/data";

export const dynamic = "force-dynamic";

export async function GET(_req: Request, ctx: { params: Promise<{ id: string }> }) {
  const { id } = await ctx.params;
  const run = await getRun(id);
  if (!run?.bundle) return NextResponse.json({ error: "no bundle for this run" }, { status: 404 });
  const bytes = await fs.readFile(path.join(DATA, "bundles", `${id}.bundle.json`));
  return new NextResponse(new Uint8Array(bytes), {
    headers: { "content-type": "application/json", "content-disposition": `attachment; filename="${id}.bundle.json"` },
  });
}
