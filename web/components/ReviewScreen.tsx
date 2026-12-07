"use client";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import type { Decisive, Reduction, Reversal, Run, TestMatrix } from "@/lib/types";
import { RankChart } from "./RankChart";

const f3 = (x: number | null | undefined) => (x == null ? "—" : x.toFixed(3));
const f4 = (x: number | null | undefined) => (x == null ? "—" : x.toFixed(4));
const cap = (s: string | null | undefined) => (s ? s[0].toUpperCase() + s.slice(1) : "—");
const short = (hk: string) => `${hk.slice(0, 6)}…${hk.slice(-4)}`;
const key = (r: { higher_uid: number; lower_uid: number }) => `${r.higher_uid}-${r.lower_uid}`;

function AlertIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <circle cx="12" cy="12" r="9.5" /><path d="M12 7v6M12 16.5v.5" strokeLinecap="round" />
    </svg>
  );
}
function CheckIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true">
      <path d="M5 12.5l4.5 4.5L19 7.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
const Arrow = () => (
  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" aria-hidden="true">
    <path d="M7 17L17 7M9 7h8v8" strokeLinecap="round" />
  </svg>
);

function Move({ delta }: { delta: number }) {
  if (delta === 0) return <span className="move">= 0</span>;
  return delta > 0
    ? <span className="move up" aria-label={`up ${delta}`}>▲ {delta}</span>
    : <span className="move down" aria-label={`down ${-delta}`}>▼ {-delta}</span>;
}

/** Group a miner's decisive responses so four identical 900 ms responses read as one row. */
function groupDecisive(rows: Decisive[]) {
  const groups = new Map<string, Decisive[]>();
  for (const r of rows) {
    const k = `${r.uid}|${r.class}`;
    groups.set(k, [...(groups.get(k) ?? []), r]);
  }
  return [...groups.values()].map((g) => {
    const lat = g.map((r) => r.latency_ms).sort((a, b) => a - b);
    const uniq = (xs: number[]) => [...new Set(xs.map((x) => x.toFixed(3)))];
    return {
      uid: g[0].uid, hotkey: g[0].hotkey, cls: g[0].class, count: g.length,
      latency: lat[0] === lat[lat.length - 1] ? `${lat[0]} ms` : `${lat[0]}–${lat[lat.length - 1]} ms`,
      rb: uniq(g.map((r) => r.reward_base)).join(" / "), rp: uniq(g.map((r) => r.reward_proposed)).join(" / "),
      seqs: g.map((r) => r.seq),
    };
  });
}

function StatePanel({ run }: { run: Run }) {
  if (run.status === "replay_failed") {
    const msg = run.failure?.message ?? "";
    return (
      <div className="state">
        <h3>Replay failed</h3>
        <p>The engine stopped at <b>{run.failure?.stage}</b>. No scores, weights or ranks are shown because none were produced.</p>
        <pre>{msg.trim().split("\n").slice(-12).join("\n")}</pre>
      </div>
    );
  }
  if (run.status === "non_reproducible") {
    const d = (run.reproducibility?.first_discrepancy ?? {}) as Record<string, string | number>;
    return (
      <div className="state">
        <h3>Non-reproducible</h3>
        <p>The base revision was replayed twice on identical inputs and produced different outputs, so the revisions were not compared.
          Rank changes measured against a moving baseline would not be evidence.</p>
        <h3 style={{ fontSize: 16, marginTop: 18 }}>First discrepancy</h3>
        <dl className="kv">
          <dt>Where</dt><dd>{String(d.where)}{d.seq != null ? ` · step ${d.seq}` : ""}</dd>
          {d.uid != null && (<><dt>Miner</dt><dd>UID {d.uid} · {String(d.hotkey)}</dd></>)}
          <dt>Run 1</dt><dd>{String(d.run1)}</dd>
          <dt>Run 2</dt><dd>{String(d.run2)}</dd>
          <dt>Digests</dt><dd>{run.reproducibility?.digests.map((x) => x.slice(0, 23) + "…").join("  ≠  ")}</dd>
        </dl>
      </div>
    );
  }
  return null;
}

export function ReviewScreen({ run, initialReductions }: { run: Run; initialReductions: Record<string, Reduction> }) {
  const reversals = run.reversals ?? [];
  const [selKey, setSelKey] = useState<string | null>(reversals[0] ? key(reversals[0]) : null);
  const [reductions, setReductions] = useState(initialReductions);
  const [loading, setLoading] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showDiff, setShowDiff] = useState(false);
  const [matrices, setMatrices] = useState<Record<string, TestMatrix>>(
    run.test_matrix && reversals[0] ? { [key(reversals[0])]: run.test_matrix } : {});
  const [testing, setTesting] = useState<string | null>(null);
  const [testError, setTestError] = useState<string | null>(null);
  const selected: Reversal | undefined = reversals.find((r) => key(r) === selKey);
  const reduction = selKey ? reductions[selKey] : undefined;
  const miners = run.miners ?? [];
  const mg = useMemo(() => Object.fromEntries(miners.map((m) => [m.hotkey, m])), [miners]);

  const reduce = useCallback(async (r: Reversal) => {
    const k = key(r);
    if (reductions[k]) return;
    setLoading(k); setError(null);
    try {
      const res = await fetch(`/api/runs/${run.id}/reduce`, {
        method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ higher_uid: r.higher_uid, lower_uid: r.lower_uid }),
      });
      const body = await res.json();
      if (!res.ok) throw new Error(body.detail || body.error || "reduction failed");
      setReductions((m) => ({ ...m, [k]: body }));
    } catch (e) {
      setError(String((e as Error).message));
    } finally {
      setLoading((cur) => (cur === k ? null : cur));
    }
  }, [reductions, run.id]);

  useEffect(() => { if (selected) void reduce(selected); }, [selected, reduce]);

  const runTests = async (r: Reversal) => {
    const k = key(r);
    setTesting(k); setTestError(null);
    try {
      const res = await fetch(`/api/runs/${run.id}/test-matrix`, {
        method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ higher_uid: r.higher_uid, lower_uid: r.lower_uid }),
      });
      const body = await res.json();
      if (!res.ok) throw new Error(body.detail || body.error || "test run failed");
      setMatrices((m) => ({ ...m, [k]: body }));
    } catch (e) {
      setTestError(String((e as Error).message));
    } finally {
      setTesting((cur) => (cur === k ? null : cur));
    }
  };
  const matrix = selKey ? matrices[selKey] : undefined;

  const pickMiner = (hk: string) => {
    const cands = reversals.filter((r) => r.higher === hk || r.lower === hk);
    if (!cands.length) return;
    const cur = cands.findIndex((r) => key(r) === selKey);
    setSelKey(key(cands[(cur + 1) % cands.length]));
  };

  const integ = run.integration ?? {};
  const isDemo = integ.kind === "demo-fixture";
  const proposedRef = run.proposed?.ref && !/^[0-9a-f]{7,40}$/.test(run.proposed.ref) ? run.proposed.ref : null;
  const policy = run.policy;
  const panelTitle = run.status === "replay_failed" ? "Replay failed"
    : run.status === "non_reproducible" ? "Non-reproducible"
    : reversals.length ? "Rank reversal" : "No rank change";

  return (
    <>
      <div className="topbar">
        <div className="crumbs"><Link href="/runs">Replay runs</Link><span aria-hidden="true">/</span><span>{run.id}</span></div>
        {run.diff != null && (
          <button className="btn" onClick={() => setShowDiff((s) => !s)} aria-expanded={showDiff}>
            {showDiff ? "Hide diff" : "View diff"} <Arrow />
          </button>
        )}
      </div>

      <h1 className="title">Scorer review</h1>
      <div className="subtitle">
        <span>{String(integ.name ?? "scorer")}</span>
        <span className={`tag ${isDemo ? "demo" : "real"}`}>{isDemo ? "Demo fixture" : "Upstream code"}</span>
        <span className="sep">·</span>
        <span>{run.label}</span>
        {proposedRef && (<><span className="sep">·</span><code>{proposedRef}</code></>)}
      </div>
      {run.story && <p className="muted small" style={{ margin: "8px 0 0", maxWidth: 880 }}>{run.story}</p>}

      {showDiff && run.diff != null && (
        <section className="card" aria-label="Scorer diff">
          <h3>Diff {run.base?.short} → {run.proposed?.short}</h3>
          <div className="diff">
            {run.diff ? run.diff.split("\n").map((l, i) => (
              <div key={i} className={l.startsWith("+") && !l.startsWith("+++") ? "add" : l.startsWith("-") && !l.startsWith("---") ? "del" : l.startsWith("@@") ? "hunk" : ""}>{l || " "}</div>
            )) : <div>No changes in the scorer directory.</div>}
          </div>
        </section>
      )}

      {/* ---------------- comparison panel ---------------- */}
      <section className="panel" aria-labelledby="panel-title">
        <div className="panel-head">
          <h2 className="panel-title" id="panel-title">{panelTitle}</h2>
          {run.base && run.proposed && (
            <div className="commits">
              <span className="commit">Base <code title={`${run.base.commit}\n${run.base.subject}`}>{run.base.short}</code></span>
              <span className="commit-sep" aria-hidden="true" />
              <span className="commit">Proposed <code title={`${run.proposed.commit}\n${run.proposed.subject}`}>{run.proposed.short}</code></span>
            </div>
          )}
        </div>

        {(run.status === "replay_failed" || run.status === "non_reproducible") ? <StatePanel run={run} /> : (
          <>
            <RankChart miners={miners} baseShort={run.base!.short} proposedShort={run.proposed!.short}
              selected={selected ? { higher: selected.higher, lower: selected.lower } : null} onPick={pickMiner} />
            {reversals.length > 0 ? (
              <>
                <p className="panel-note">Select a reversed pair to find the recorded work that reproduces it.</p>
                <div className="pairs" role="group" aria-label="Reversed pairs">
                  {reversals.map((r) => (
                    <button key={key(r)} className="pair" aria-pressed={key(r) === selKey} onClick={() => setSelKey(key(r))}>
                      UID {r.lower_uid} overtook UID {r.higher_uid}
                      {r.policy_relevant && <span className="flag">policy</span>}
                    </button>
                  ))}
                </div>
              </>
            ) : (
              <p className="panel-note">Every miner kept its rank. Scores may still differ; see the table below.</p>
            )}
          </>
        )}
        <div className="panel-foot">
          <span>{run.scope}</span>
          <span>{run.inputs.steps} steps · {run.inputs.responses} responses · {run.inputs.miners} miners · seed {run.inputs.hashes.seed}</span>
        </div>
      </section>

      {/* ---------------- why the ranks changed ---------------- */}
      {selected && (
        <section className="card" aria-labelledby="why-title">
          <div className="card-head">
            <h2 id="why-title">Why the ranks changed</h2>
            {policy && (policy.status === "failed"
              ? <span className="badge fail"><AlertIcon /> Policy failed</span>
              : <span className="badge pass"><CheckIcon /> Policy passed</span>)}
            {!selected.policy_relevant && <span className="badge neutral">Informational rank change</span>}
          </div>

          {loading === selKey && !reduction && (
            <div className="loading" role="status"><span className="spinner" />
              Replaying both scorers on subsets of {run.inputs.steps} recorded steps to find a reproducing case…</div>
          )}
          {error && !reduction && <p className="cls-empty" role="alert">{error}</p>}

          {reduction && reduction.status !== "reproduced" && (
            <p>{reduction.message ?? "This reversal could not be reproduced from a subset of the recorded work."}</p>
          )}

          {reduction && reduction.status === "reproduced" && (
            <>
              <div className="why">
                <div>
                  <h3>Decisive responses</h3>
                  <div className="scroll">
                    <table className="t">
                      <thead><tr><th>Miner</th><th>Response</th><th className="num">Latency</th>
                        <th className="num">Reward {run.base?.short}</th><th className="num">Reward {run.proposed?.short}</th></tr></thead>
                      <tbody>
                        {groupDecisive(reduction.decisive).map((g) => (
                          <tr key={`${g.uid}-${g.cls}`}>
                            <td><span className="uid">UID {g.uid}</span><div className="muted small mono" title={g.hotkey}>{short(g.hotkey)}</div></td>
                            <td className={`cls-${g.cls}`}>{cap(g.cls)}{g.count > 1 && <span className="muted small"> × {g.count}</span>}</td>
                            <td className="num">{g.latency}</td>
                            <td className="num">{g.rb}</td>
                            <td className="num">{g.rp}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="facts">
                    <span>Reproducing case <b>{reduction.reduced.steps} of {reduction.original.steps}</b> steps</span>
                    <span><b>{reduction.reduced.responses} of {reduction.original.responses}</b> responses</span>
                    <span>steps kept <b className="mono">{reduction.kept_seqs.join(", ")}</b></span>
                    <span><b>{reduction.replays}</b> replays</span>
                    <span>{reduction.verified ? <><CheckIcon /> verified in fresh workers</> : "not verified"}</span>
                  </div>
                  <p className="muted small" style={{ marginTop: 10 }}>
                    {reduction.minimality.claim ?? "Minimality not established: only a reproducing case is claimed."}
                  </p>
                </div>
                <div>
                  <p className="headline">{reduction.explanation?.headline}</p>
                  <ul className="explain">{reduction.explanation?.lines.map((l, i) => <li key={i}>{l}</li>)}</ul>
                  {policy && (
                    <p className="small" style={{ margin: 0 }}>
                      <b>Policy:</b> {policy.title}{" "}
                      {policy.status === "failed"
                        ? <span className="cls-empty">Violated on {policy.proposed.violation_count} of {policy.proposed.pairs_checked} pairs under {run.proposed?.short}{policy.base.passed ? `; held on every pair under ${run.base?.short}` : ""}.</span>
                        : <span>Held on all {policy.proposed.pairs_checked} pairs.</span>}
                    </p>
                  )}
                  <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginTop: 4 }}>
                    <a className="btn primary" href={`/api/runs/${run.id}/export?higher_uid=${selected.higher_uid}&lower_uid=${selected.lower_uid}`}>
                      Export regression test <Arrow />
                    </a>
                  </div>
                </div>
              </div>
              <div style={{ marginTop: 22, borderTop: "1px solid var(--gray-200)", paddingTop: 18 }}>
                <div className="card-head" style={{ marginBottom: 12 }}>
                  <h3 style={{ margin: 0 }}>Exported test on each revision</h3>
                  {matrix && <span className="mono small muted">{matrix.tests.find((t) => t.endsWith(".py"))?.split("/").pop()}</span>}
                </div>
                {matrix ? <MatrixCells matrix={matrix} /> : testing === selKey ? (
                  <div className="loading" role="status"><span className="spinner" />Exporting the test and running pytest on each revision in isolated workers…</div>
                ) : (
                  <button className="btn" onClick={() => runTests(selected)}>
                    Run the exported test on {run.base?.short} and {run.proposed?.short}{run.fix_ref ? " and the fix" : ""}
                  </button>
                )}
                {testError && !matrix && <p className="cls-empty small" role="alert">{testError}</p>}
                {matrix && (
                  <>
                    <p className="small muted">{matrix.as_expected
                      ? "As expected: the test passes on the known-good base and fails on the proposed revision."
                      : "Unexpected outcome: the test does not separate the revisions as expected. See the pytest output in the cells."}
                      {" "}The test runs the scorer directly; no Steech code is needed to run it.</p>
                    <div className="cmd">STEECH_SCORER_DIR=path/to/scorer pytest tests/steech</div>
                  </>
                )}
              </div>
            </>
          )}
        </section>
      )}

      {/* ---------------- after the fix ---------------- */}
      {run.evidence_rerun && <EvidenceRerunCard run={run} />}

      {/* ---------------- miners table ---------------- */}
      {miners.length > 0 && (
        <section className="card" aria-labelledby="miners-title">
          <div className="card-head"><h2 id="miners-title">Miners</h2>
            <span className="muted small">Ranked by {run.results?.proposed.rank_rule}. Weights: L1-normalized scores before chain processing.</span></div>
          <div className="scroll">
            <table className="t">
              <thead><tr><th>Miner</th><th>Hotkey</th><th className="num">Base score</th><th className="num">Proposed score</th>
                <th className="num">Base weight</th><th className="num">Proposed weight</th><th className="num">Rank</th><th>Move</th></tr></thead>
              <tbody>
                {miners.map((m) => (
                  <tr key={m.hotkey} className={selected && (m.hotkey === selected.higher || m.hotkey === selected.lower) ? "sel" : ""}>
                    <td className="uid">UID {m.uid}</td>
                    <td className="mono small" title={m.hotkey}>{short(m.hotkey)}</td>
                    <td className="num">{f4(m.base.score)}</td><td className="num">{f4(m.proposed.score)}</td>
                    <td className="num">{f4(m.base.weight)}</td><td className="num">{f4(m.proposed.weight)}</td>
                    <td className="num">{m.base.rank} → {m.proposed.rank}</td>
                    <td><Move delta={m.rank_delta} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="card grid2" aria-label="Reproducibility">
        <div>
          <h3>Reproducibility</h3>
          <dl className="kv" style={{ fontSize: 13 }}>
            <dt>Dataset</dt><dd>{run.inputs.hashes.dataset.slice(0, 30)}…</dd>
            <dt>Initial state</dt><dd>{run.inputs.hashes.initial_state.slice(0, 30)}…</dd>
            <dt>Config</dt><dd>{run.inputs.hashes.config.slice(0, 30)}…</dd>
            <dt>Baseline ×2</dt><dd>{run.reproducibility ? (run.reproducibility.identical ? "identical" : "different") : "—"}</dd>
            {run.environment && (<><dt>Python</dt><dd>{run.environment.python} {Object.entries(run.environment.packages).map(([k, v]) => `${k}==${v}`).join(" ")}</dd></>)}
            {run.digest && (<><dt>Result digest</dt><dd>{run.digest.slice(0, 30)}…</dd></>)}
          </dl>
          <p className="muted small">{run.inputs.label}. {run.inputs.source}.</p>
        </div>
        <div>
          <h3>Replay bundle</h3>
          {run.bundle ? (
            <>
              <p className="small">{run.bundle.verified ? "Re-verified after export: " : "Not verified: "}{run.bundle.checks.filter((c) => c.ok).length} of {run.bundle.checks.length} checks passed.</p>
              <div className="cmd">steech verify web/data/{run.bundle.path}</div>
              <p style={{ marginTop: 12 }}><a className="btn ghost" href={`/api/runs/${run.id}/bundle`}>Download bundle <Arrow /></a></p>
            </>
          ) : <p className="muted small">Bundles are written for runs that completed a comparison: <code>steech bundle --run …</code></p>}
          <p className="muted small">Isolation: separate interpreter, credential-free environment
            {run.isolation?.rlimits ? ", CPU/memory limits" : ""}{run.isolation?.network_namespace ? ", no network" : ""}; timeout {String(run.isolation?.timeout_s)} s.</p>
        </div>
      </section>
    </>
  );
}

function EvidenceRerunCard({ run }: { run: Run }) {
  const ev = run.evidence_rerun!;
  const labels = Object.keys(ev.revisions);
  const groups = new Map<string, typeof ev.decisive>();
  for (const d of ev.decisive) groups.set(`${d.uid}|${d.class}`, [...(groups.get(`${d.uid}|${d.class}`) ?? []), d]);
  return (
    <section className="card" aria-labelledby="rerun-title">
      <div className="card-head"><h2 id="rerun-title">Same evidence, after the fix</h2>
        <span className="muted small">Reproducing case from <Link href={`/runs/${ev.source_run}`}>{ev.source_run}</Link>, replayed on three revisions</span></div>
      <div className="scroll">
        <table className="t">
          <thead><tr><th>Miner</th><th>Response</th><th className="num">Latency</th>
            {labels.map((l) => <th key={l} className="num">{cap(l)} <span className="mono">{ev.revisions[l].short}</span></th>)}</tr></thead>
          <tbody>
            {[...groups.values()].map((g) => (
              <tr key={`${g[0].uid}-${g[0].class}`}>
                <td className="uid">UID {g[0].uid}</td>
                <td className={`cls-${g[0].class}`}>{cap(g[0].class)} <span className="muted small">× {g.length}</span></td>
                <td className="num">{g[0].latency_ms} ms</td>
                {labels.map((l) => <td key={l} className="num">{f3(g[0].rewards[l])}</td>)}
              </tr>
            ))}
            <tr>
              <td colSpan={3}><b>Valid pair order kept?</b></td>
              {labels.map((l) => <td key={l} className="num">{ev.pair_rank[l].higher_first ? "yes" : <span className="cls-empty">no</span>}</td>)}
            </tr>
          </tbody>
        </table>
      </div>
      <h3 style={{ marginTop: 22 }}>Speed still separates equally valid responses</h3>
      <p className="small muted">{ev.control.note}</p>
      <div className="scroll">
        <table className="t">
          <thead><tr><th>Response</th>{labels.map((l) => <th key={l} className="num">{cap(l)}</th>)}</tr></thead>
          <tbody>
            <tr><td>Valid, UID {ev.control.faster.uid}, {ev.control.faster.latency_ms} ms</td>{labels.map((l) => <td key={l} className="num">{f3(ev.control.rewards[l].faster)}</td>)}</tr>
            <tr><td>Valid, UID {ev.control.slower.uid}, {ev.control.slower.latency_ms} ms</td>{labels.map((l) => <td key={l} className="num">{f3(ev.control.rewards[l].slower)}</td>)}</tr>
          </tbody>
        </table>
      </div>
    </section>
  );
}

function MatrixCells({ matrix }: { matrix: TestMatrix }) {
  return (
    <div className="matrix">
      {matrix.results.map((r) => (
        <details key={r.short + r.ref} className={`cell ${r.passed ? "pass" : "fail"}`}>
          <summary style={{ listStyle: "none", cursor: "pointer" }}>
            <div className="res">{r.passed ? <CheckIcon /> : <AlertIcon />}{r.passed ? "Pass" : "Fail"}
              <span className="muted small" style={{ fontWeight: 400 }}>expected {r.expected}</span></div>
            <div style={{ marginTop: 6 }}><code>{r.short}</code> <span className="small">{/^[0-9a-f]{40}$/.test(r.ref) ? "" : r.ref}</span></div>
            <div className="muted small">{r.subject}</div>
          </summary>
          <pre className="small" style={{ whiteSpace: "pre-wrap", maxHeight: 220, overflow: "auto", marginBottom: 0 }}>{r.output.trim().split("\n").slice(-14).join("\n")}</pre>
        </details>
      ))}
    </div>
  );
}
