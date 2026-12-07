import Link from "next/link";
import { listRuns } from "@/lib/data";

export const dynamic = "force-dynamic";
const LABEL: Record<string, string> = {
  policy_failed: "Policy failed", rank_changed: "Rank changed", no_rank_change: "No rank change",
  replay_failed: "Replay failed", non_reproducible: "Non-reproducible",
};

export default async function Runs() {
  const runs = await listRuns();
  return (
    <>
      <div className="topbar"><div className="crumbs"><span>Replay runs</span></div></div>
      <h1 className="title">Replay runs</h1>
      <p className="subtitle">Every run below was produced by <code>steech demo run</code> from pinned commits.</p>
      <section className="card">
        {runs.length === 0 ? <p>No runs yet. Run <code>npm run demo</code> from the repository root.</p> : (
          <ul className="list">
            {runs.map((r) => (
              <li key={r.id}>
                <Link href={`/runs/${r.id}`}>
                  <span className="mono">{r.id}</span>
                  <span>{r.label}<br /><span className="muted small">
                    <span className={`tag ${r.integration === "upstream" ? "real" : "demo"}`}>{r.integration === "upstream" ? "Upstream code" : "Demo fixture"}</span>{" "}
                    <code>{r.base ?? "?"}</code> → <code>{r.proposed ?? "?"}</code></span></span>
                  <span className={`badge ${r.status === "policy_failed" || r.status === "replay_failed" || r.status === "non_reproducible" ? "fail" : "neutral"}`}>{LABEL[r.status]}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
