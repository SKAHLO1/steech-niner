import { NextResponse } from "next/server";
import { promises as fs, existsSync } from "fs";
import path from "path";
import { DATA, REPO_ROOT, findReversal, getRun, reductionFile, steech } from "@/lib/data";

export const dynamic = "force-dynamic";

/** Export the pair's regression test (if needed) and run it on base, proposed and, when known, the fix. */
export async function POST(req: Request, ctx: { params: Promise<{ id: string }> }) {
  const { id } = await ctx.params;
  const run = await getRun(id);
  if (!run?.base || !run.proposed) return NextResponse.json({ error: "unknown run" }, { status: 404 });
  const body = await req.json().catch(() => ({}));
  const hi = Number(body.higher_uid), lo = Number(body.lower_uid);
  if (!findReversal(run, hi, lo)) return NextResponse.json({ error: "that pair did not reverse in this run" }, { status: 400 });
  const red = reductionFile(id, hi, lo);
  if (!existsSync(red)) return NextResponse.json({ error: "find the reproducing case first" }, { status: 409 });

  const name = `${id}__uid${hi}__uid${lo}`;
  const out = path.join(DATA, "matrices", `${name}.json`);
  if (existsSync(out)) return NextResponse.json(JSON.parse(await fs.readFile(out, "utf-8")));

  const testsDir = path.join(DATA, "exports", name);
  if (!existsSync(testsDir)) {
    const res = await steech(["export-test", "--run", path.join("web", "data", "runs", `${id}.json`),
      "--reduction", path.relative(REPO_ROOT, red), "--dir", path.relative(REPO_ROOT, testsDir)]);
    if (!existsSync(testsDir)) return NextResponse.json({ error: "export failed", detail: res.stderr.slice(-2000) }, { status: 500 });
  }
  const inv = (run as unknown as { invocation: { repo: string; subdir?: string; adapter?: string | null } }).invocation;
  const revs: [string, string][] = [[run.base.commit, "pass"], [run.proposed.commit, "fail"]];
  if (run.fix_ref) revs.push([run.fix_ref, "pass"]);
  const args = ["test-matrix", "--repo", inv.repo, "--tests", path.relative(REPO_ROOT, testsDir),
    "--out", path.relative(REPO_ROOT, out)];
  if (inv.subdir) args.push("--subdir", inv.subdir);
  if (inv.adapter) args.push("--adapter", inv.adapter);
  for (const [r] of revs) args.push("--rev", r);
  const res = await steech(args);
  if (!existsSync(out)) return NextResponse.json({ error: "test run failed", detail: (res.stderr || res.stdout).slice(-2000) }, { status: 500 });
  const matrix = JSON.parse(await fs.readFile(out, "utf-8"));
  matrix.results.forEach((r: { expected?: string }, i: number) => { r.expected = revs[i][1]; });
  matrix.tests = (await fs.readdir(testsDir)).sort();
  matrix.as_expected = matrix.results.every((r: { passed: boolean; expected: string }) => r.passed === (r.expected === "pass"));
  await fs.writeFile(out, JSON.stringify(matrix, null, 2));
  return NextResponse.json(matrix);
}
