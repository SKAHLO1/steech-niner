import { promises as fs } from "fs";
import path from "path";
import { REPO_ROOT } from "@/lib/data";

export const dynamic = "force-dynamic";

export default async function Policies() {
  const raw = await fs.readFile(path.join(REPO_ROOT, "examples", "demo", "policy.json"), "utf-8").catch(() => "{}");
  const p = JSON.parse(raw);
  return (
    <>
      <div className="topbar"><div className="crumbs"><span>Policies</span></div></div>
      <h1 className="title">Policies</h1>
      <p className="subtitle">A rank change alone is informational. A policy violation fails the check.</p>
      <section className="card">
        <h2 style={{ marginBottom: 10 }}>{p.title}</h2>
        <p className="small muted">Response classes come from the policy&apos;s oracle, never from the scorer under review.
          Oracle <code>{p.oracle}</code>: valid iff <code>output == query * 2</code> (the doubling task from
          opentensor/bittensor-subnet-template); <code>None</code> or empty output is empty; anything else is invalid.</p>
        <p className="small">Measure <code>{p.measure}</code>: on every recorded step, each <b>{p.higher}</b> response must earn
          strictly more than each <b>{p.lower}</b> response.</p>
        <div className="cmd">{JSON.stringify(p, null, 2)}</div>
        <p className="muted small">Edit <code>examples/demo/policy.json</code> or pass <code>--policy</code> to <code>steech compare</code>.</p>
      </section>
    </>
  );
}
