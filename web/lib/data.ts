import { promises as fs, existsSync } from "fs";
import path from "path";
import { spawn } from "child_process";
import type { Reduction, Run } from "./types";

export const REPO_ROOT = path.resolve(process.cwd(), "..");
export const DATA = path.join(process.cwd(), "data");
const RUN_ID = /^[a-z0-9][a-z0-9-]{0,40}$/;

export function pythonBin(): string {
  if (process.env.STEECH_PYTHON) return process.env.STEECH_PYTHON;
  const win = path.join(REPO_ROOT, ".venv", "Scripts", "python.exe");
  const nix = path.join(REPO_ROOT, ".venv", "bin", "python");
  return existsSync(win) ? win : existsSync(nix) ? nix : "python3";
}

export async function listRuns(): Promise<{ id: string; label: string; status: string; base: string; proposed: string; integration: string }[]> {
  try {
    const idx = JSON.parse(await fs.readFile(path.join(DATA, "runs", "index.json"), "utf-8"));
    return idx.runs;
  } catch {
    return [];
  }
}

export async function getRun(id: string): Promise<Run | null> {
  if (!RUN_ID.test(id)) return null;
  try {
    return JSON.parse(await fs.readFile(path.join(DATA, "runs", `${id}.json`), "utf-8"));
  } catch {
    return null;
  }
}

export function reductionFile(runId: string, hiUid: number, loUid: number) {
  return path.join(DATA, "reductions", `${runId}__uid${hiUid}__uid${loUid}.json`);
}

export async function cachedReductions(runId: string): Promise<Record<string, Reduction>> {
  const out: Record<string, Reduction> = {};
  try {
    for (const f of await fs.readdir(path.join(DATA, "reductions"))) {
      const m = f.match(/^(.+)__uid(\d+)__uid(\d+)\.json$/);
      if (m && m[1] === runId) out[`${m[2]}-${m[3]}`] = JSON.parse(await fs.readFile(path.join(DATA, "reductions", f), "utf-8"));
    }
  } catch { /* none yet */ }
  return out;
}

/** Run the steech CLI from the repository root. Arguments are passed as an array, never through a shell. */
export function steech(args: string[], timeoutMs = 300_000): Promise<{ code: number; stdout: string; stderr: string }> {
  return new Promise((resolve) => {
    const child = spawn(pythonBin(), ["-m", "steech", ...args], { cwd: REPO_ROOT, shell: false });
    let stdout = "", stderr = "";
    const timer = setTimeout(() => child.kill(), timeoutMs);
    child.stdout.on("data", (d) => (stdout += d));
    child.stderr.on("data", (d) => (stderr += d));
    child.on("close", (code) => { clearTimeout(timer); resolve({ code: code ?? 1, stdout, stderr }); });
    child.on("error", (e) => { clearTimeout(timer); resolve({ code: 1, stdout, stderr: String(e) }); });
  });
}

/** Check a reversal named by UIDs exists in the run; returns hotkeys. */
export function findReversal(run: Run, hiUid: number, loUid: number) {
  return run.reversals?.find((r) => r.higher_uid === hiUid && r.lower_uid === loUid) ?? null;
}
