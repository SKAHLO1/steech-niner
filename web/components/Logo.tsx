export function LogoMark({ size = 34 }: { size?: number }) {
  // Two stepped bands: the same step that the rank chart uses.
  return (
    <svg width={size} height={size * 0.62} viewBox="0 0 50 31" aria-hidden="true">
      <path d="M2 13 H18 L24 4 H48 V10 H27 L21 19 H2 Z" fill="var(--crimson)" />
      <path d="M2 23 H22 L27 16 H48 V22 H30 L25 29 H2 Z" fill="var(--crimson)" />
    </svg>
  );
}

export function Logo() {
  return (
    <span className="logo">
      <LogoMark />
      <span className="logo-word">Steech Niner</span>
    </span>
  );
}
