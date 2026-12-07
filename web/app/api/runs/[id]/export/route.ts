import { NextResponse } from "next/server";
import { promises as fs, existsSync } from "fs";
import path from "path";
import { DATA, findReversal, getRun, reductionFile, steech, REPO_ROOT } from "@/lib/data";

export const dynamic = "force-dynamic";

export async function GET(req: Request, ctx: { params: Promise<{ id: string }> }) {
  const { id } = await ctx.params;
  const run = await getRun(id);
  if (!run) return NextResponse.json({ error: "unknown run" }, { status: 404 });
  const u = new URL(req.url);
  const hi = Number(u.searchParams.get("higher_uid")), lo = Number(u.searchParams.get("lower_uid"));
  if (!findReversal(run, hi, lo)) return NextResponse.json({ error: "that pair did not reverse in this run" }, { status: 400 });
  const red = reductionFile(id, hi, lo);
  if (!existsSync(red)) return NextResponse.json({ error: "find the reproducing case first" }, { status: 409 });
  const name = `${id}__uid${hi}__uid${lo}.zip`;
  const zip = path.join(DATA, "exports", name);
  if (!existsSync(zip)) {
    const res = await steech(["export-test", "--run", path.join("web", "data", "runs", `${id}.json`),
      "--reduction", path.relative(REPO_ROOT, red), "--zip", path.relative(REPO_ROOT, zip)]);
    if (!existsSync(zip)) return NextResponse.json({ error: "export failed", detail: res.stderr.slice(-2000) }, { status: 500 });
  }
  const bytes = await fs.readFile(zip);
  return new NextResponse(new Uint8Array(bytes), {
    headers: { "content-type": "application/zip", "content-disposition": `attachment; filename="steech-regression-${name}"` },
  });
}
