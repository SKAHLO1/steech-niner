export type Status = "policy_failed" | "rank_changed" | "no_rank_change" | "replay_failed" | "non_reproducible";

export interface Revision { repo: string; ref: string; commit: string; short: string; tree: string; subject: string }
export interface Side { score: number; weight: number | null; rank: number }
export interface Miner { hotkey: string; uid: number; base: Side; proposed: Side; rank_delta: number; affected: boolean }
export interface Reversal {
  higher: string; lower: string; higher_uid: number; lower_uid: number;
  higher_class: string | null; lower_class: string | null; policy_relevant: boolean; rank_span: number;
}
export interface Violation {
  seq: number; query: number;
  higher: { uid: number; class: string; latency_ms: number; reward: number };
  lower: { uid: number; class: string; latency_ms: number; reward: number };
}
export interface PolicyEval { passed: boolean; pairs_checked: number; violation_count: number; violations: Violation[] }
export interface TestMatrix { tests: string[]; results: TestResult[]; as_expected: boolean }
export interface TestResult { ref: string; short: string; subject: string; passed: boolean; expected: string; output: string }

export interface Run {
  id: string; label: string; status: Status; scope: string; story?: string;
  base?: Revision; proposed?: Revision; diff?: string | null;
  integration?: Record<string, unknown> & { name?: string; kind?: string; label?: string; upstream?: string; upstream_commit?: string };
  inputs: {
    hashes: { dataset: string; initial_state: string; config: string; seed: number };
    id: string; label: string; synthetic: boolean; source: string; steps: number; responses: number; miners: number;
  };
  config: Record<string, number>;
  isolation: Record<string, unknown>;
  environment?: { python: string; packages: Record<string, string | null> };
  failure?: { stage: string; message: string };
  reproducibility?: { identical: boolean; digests: string[]; first_discrepancy: Record<string, unknown> | null };
  results?: { base: { digest: string; rank_rule: string }; proposed: { digest: string; rank_rule: string } };
  miners?: Miner[];
  reversals?: Reversal[];
  policy?: { id: string; title: string; status: "failed" | "passed"; preexisting: boolean; base: PolicyEval; proposed: PolicyEval };
  policy_spec?: Record<string, string> | null;
  test_matrix?: { tests: string[]; results: TestResult[]; as_expected: boolean };
  bundle?: { path: string; digest: string; verified: boolean; command: string; checks: { check: string; ok: boolean }[] };
  evidence_rerun?: EvidenceRerun;
  fix_ref?: string;
  digest?: string;
}

export interface Decisive {
  seq: number; query: number; hotkey: string; uid: number; output: number | null; latency_ms: number;
  class: string | null; reward_base: number; reward_proposed: number;
}
export interface Reduction {
  status: string; message?: string;
  pair: { higher: string; lower: string; higher_uid: number; lower_uid: number };
  original: { steps: number; responses: number }; reduced: { steps: number; responses: number };
  kept_seqs: number[]; decisive: Decisive[]; context: Decisive[];
  scores: { base: Record<string, { uid: number; score: number; rank_in_pair: number }>; proposed: Record<string, { uid: number; score: number; rank_in_pair: number }> } | null;
  verified: boolean; minimality: { one_minimal_over_steps: boolean; claim: string | null };
  replays: number; method: string;
  explanation?: { headline: string; lines: string[] };
}
export interface EvidenceRerun {
  source_run: string;
  revisions: Record<string, { short: string; subject: string }>;
  decisive: { seq: number; uid: number; class: string; latency_ms: number; rewards: Record<string, number> }[];
  pair_rank: Record<string, { higher_first: boolean }>;
  control: { seq: number; note: string; faster: { uid: number; latency_ms: number }; slower: { uid: number; latency_ms: number };
    rewards: Record<string, { faster: number; slower: number }> };
}
