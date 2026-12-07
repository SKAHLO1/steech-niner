"use client";
import type { Miner } from "@/lib/types";

interface Props {
  miners: Miner[];
  selected: { higher: string; lower: string } | null;
  onPick: (hotkey: string) => void;
  baseShort: string;
  proposedShort: string;
}

const pad2 = (n: number) => String(n).padStart(2, "0");

/**
 * Stepped rank lines: flat at the base rank, one diagonal step, flat at the proposed rank,
 * echoing the logo. Both endpoints carry rank and UID so the chart reads without color.
 */
const WIDE = { W: 1000, row: 54, font: 17, xL: 168, x1: 390, x2: 610, xR: 832, rankL: 18, uidL: 58, rankR: 856, uidR: 896 };
const COMPACT = { W: 520, row: 50, font: 21, xL: 126, x1: 200, x2: 320, xR: 394, rankL: 4, uidL: 34, rankR: 404, uidR: 434 };

export function RankChart(props: Props) {
  return (
    <>
      <Chart {...props} g={WIDE} className="chart chart-wide" />
      <Chart {...props} g={COMPACT} className="chart chart-compact" />
    </>
  );
}

function Chart({ miners, selected, onPick, baseShort, proposedShort, g, className }: Props & { g: typeof WIDE; className: string }) {
  const n = miners.length;
  const { W, row, xL, x1, x2, xR } = g;
  const top = 44, H = top + n * row + 8;
  const y = (rank: number) => top + (rank - 0.5) * row;
  const sel = new Set(selected ? [selected.higher, selected.lower] : []);
  const ordered = [...miners].sort((a, b) => Number(sel.has(a.hotkey)) - Number(sel.has(b.hotkey)));
  const color = (m: Miner) => {
    if (!selected) return m.affected ? "#9a9a9f" : "#4b4c51";
    if (m.hotkey === selected.lower) return "var(--crimson)";
    if (m.hotkey === selected.higher) return "#ececee";
    return "#45464b";
  };
  const width = (m: Miner) => (sel.has(m.hotkey) ? 4.5 : m.affected ? 2.2 : 1.6);
  const flat = miners.every((m) => !m.affected);

  return (
    <svg className={className} style={{ fontSize: g.font }} viewBox={`0 0 ${W} ${H}`} role="img"
      aria-label={`Ranks under base ${baseShort} on the left and proposed ${proposedShort} on the right`}>
      <text x={xL} y={22} className="lbl" textAnchor="middle" fontSize={g.font * 0.75}>BASE {baseShort}</text>
      <text x={xR} y={22} className="lbl" textAnchor="middle" fontSize={g.font * 0.75}>PROPOSED {proposedShort}</text>
      {ordered.map((m) => {
        const yb = y(m.base.rank), yp = y(m.proposed.rank);
        const d = `M ${xL} ${yb} H ${x1} L ${x2} ${yp} H ${xR}`;
        const on = sel.has(m.hotkey);
        return (
          <g key={m.hotkey}>
            <path d={d} className="hit" stroke="transparent" strokeWidth={22} fill="none"
              onClick={() => onPick(m.hotkey)} role="button" tabIndex={0}
              aria-label={`UID ${m.uid}: rank ${m.base.rank} under base, ${m.proposed.rank} under proposed`}
              onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onPick(m.hotkey); } }} />
            <path d={d} className="ln" stroke={color(m)} strokeWidth={width(m)} fill="none"
              strokeLinejoin="miter" pointerEvents="none" strokeDasharray={!flat && !m.affected && !on ? "2 6" : undefined} />
            <circle cx={xL} cy={yb} r={on ? 8 : 5} fill={color(m)} pointerEvents="none" />
            <circle cx={xR} cy={yp} r={on ? 8 : 5} fill={color(m)} pointerEvents="none" />
            <text x={g.rankL} y={yb + 6} className={`lbl lbl-rank${on ? " on" : ""}`}>{pad2(m.base.rank)}</text>
            <text x={g.uidL} y={yb + 6} className={`lbl${on ? " on" : ""}`}>UID {m.uid}</text>
            <text x={g.rankR} y={yp + 6} className={`lbl lbl-rank${on ? " on" : ""}`}>{pad2(m.proposed.rank)}</text>
            <text x={g.uidR} y={yp + 6} className={`lbl${on ? " on" : ""}`}>UID {m.uid}</text>
          </g>
        );
      })}
    </svg>
  );
}
