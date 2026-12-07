import { NextResponse } from "next/server";
import { promises as fs, existsSync } from "fs";
import path from "path";
import { findReversal, getRun, reductionFile, steech } from "@/lib/data";

export const dynamic = "force-dynamic";
const inflight = new Map<string, Promise<Response>>();

export async function POST(req: Request, ctx: { params: Promise<{ id: string }> }) {
  const { id } = await ctx.params;
  const run = await getRun(id);
  if (!run) return NextResponse.json({ error: "unknown run" }, { status: 404 });
  const body = await req.json().catch(() => ({}));
  const hi = Number(body.higher_uid), lo = Number(body.lower_uid);
  const rev = findReversal(run, hi, lo);
  if (!rev) return NextResponse.json({ error: "that pair did not reverse in this run" }, { status: 400 });
  const file = reductionFile(id, hi, lo);
  if (existsSync(file)) return NextResponse.json(JSON.parse(await fs.readFile(file, "utf-8")));
  const key = `${id}:${hi}:${lo}`;
  if (!inflight.has(key)) {
    inflight.set(key, (async () => {
      const runPath = path.join("web", "data", "runs", `${id}.json`);
      const out = path.relative(path.resolve(process.cwd(), ".."), file);
      const res = await steech(["reduce", "--run", runPath, "--higher", `uid:${hi}`, "--lower", `uid:${lo}`, "--out", out]);
      if (!existsSync(file)) {
        return NextResponse.json({ error: "reduction failed", detail: (res.stderr || res.stdout).slice(-2000) }, { status: 500 });
      }
      return NextResponse.json(JSON.parse(await fs.readFile(file, "utf-8")));
    })().finally(() => setTimeout(() => inflight.delete(key), 0)));
  }
  return (await inflight.get(key)!).clone();
}
