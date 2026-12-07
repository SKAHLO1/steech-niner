"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Logo } from "./Logo";

const items = [
  { href: "/workspaces", label: "Workspaces", icon: <path d="M4 8l8-4 8 4-8 4-8-4zm0 4l8 4 8-4M4 16l8 4 8-4" /> },
  { href: "/runs", label: "Replay runs", icon: <path d="M7 5l12 7-12 7V5z" /> },
  { href: "/policies", label: "Policies", icon: <path d="M12 3l7 3v6c0 4-3 7-7 9-4-2-7-5-7-9V6l7-3z" /> },
];

export function Nav() {
  const path = usePathname();
  return (
    <nav className="nav" aria-label="Main">
      <Link href="/runs/run-001" className="nav-brand" aria-label="Steech Niner home"><Logo /></Link>
      <ul>
        {items.map((it) => {
          const active = path.startsWith(it.href);
          return (
            <li key={it.href}>
              <Link href={it.href} className={active ? "nav-item active" : "nav-item"} aria-current={active ? "page" : undefined}>
                <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round" aria-hidden="true">{it.icon}</svg>
                <span>{it.label}</span>
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
