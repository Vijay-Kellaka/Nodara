"use client";

import {
  FileSearch,
  LayoutDashboard,
  Menu,
  Settings,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type ReactNode } from "react";

import { GlobalSearch } from "@/components/global-search";
import { ThemeToggle } from "@/components/theme-toggle";

const NAV_ITEMS = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/investigations", label: "Investigations", icon: FileSearch },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);

  const isActive = (href: string) => {
    if (href === "/") return pathname === "/";
    return pathname === href || pathname.startsWith(`${href}/`);
  };

  return (
    <div className="min-h-screen bg-bg text-text">
      <header className="sticky top-0 z-40 h-14 border-b border-border bg-surface/95">
        <div className="mx-auto flex h-full max-w-[1440px] items-center gap-4 px-4 sm:px-6">
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => setMobileOpen((prev) => !prev)}
              aria-label="Toggle navigation menu"
              className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-border text-text-secondary hover:text-text md:hidden"
            >
              {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
            </button>

            <Link
              href="/"
              className="flex items-center gap-2 text-sm font-semibold tracking-[0.14em] text-text"
            >
              <span
                className="inline-block h-2.5 w-2.5 rounded-[2px] bg-text"
                aria-hidden="true"
              />
              <span>NODARA</span>
            </Link>

            <span className="hidden rounded border border-border bg-surface-subtle px-1.5 py-0.5 font-mono text-[10px] text-text-muted lg:inline-block">
              BASE · 8453
            </span>
          </div>

          <nav
            aria-label="Primary navigation"
            className="hidden items-center gap-1 md:flex"
          >
            {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
              const active = isActive(href);
              return (
                <Link
                  key={href}
                  href={href}
                  className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors ${
                    active
                      ? "bg-surface-subtle text-text"
                      : "text-text-muted hover:bg-surface-subtle/60 hover:text-text"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {label}
                </Link>
              );
            })}
          </nav>

          <div className="ml-auto hidden w-full max-w-md md:block">
            <GlobalSearch size="compact" />
          </div>

          <div className="ml-auto flex items-center gap-2 md:ml-0">
            <ThemeToggle compact />
          </div>
        </div>
      </header>

      {mobileOpen && (
        <div className="border-b border-border bg-surface px-4 py-3 md:hidden">
          <div className="mb-3">
            <GlobalSearch size="compact" />
          </div>
          <nav aria-label="Mobile navigation" className="flex flex-col gap-1">
            {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
              const active = isActive(href);
              return (
                <Link
                  key={href}
                  href={href}
                  onClick={() => setMobileOpen(false)}
                  className={`inline-flex items-center gap-2 rounded-md px-3 py-2 text-sm font-medium transition-colors ${
                    active
                      ? "bg-surface-subtle text-text"
                      : "text-text-muted hover:bg-surface-subtle/60 hover:text-text"
                  }`}
                >
                  <Icon className="h-4 w-4" />
                  {label}
                </Link>
              );
            })}
          </nav>
        </div>
      )}

      <main className="mx-auto w-full max-w-[1440px] px-4 py-6 sm:px-6 sm:py-8">
        {children}
      </main>

      <footer className="mt-12 border-t border-border">
        <div className="mx-auto flex max-w-[1440px] flex-col items-start justify-between gap-2 px-4 py-4 text-[11px] text-text-muted sm:flex-row sm:items-center sm:px-6">
          <span>
            NODARA — Evidence-backed blockchain intelligence on Base Mainnet (Chain ID 8453).
          </span>
          <span>
            Risk indicators are deterministic analytical signals, not proof of malicious activity.
          </span>
        </div>
      </footer>
    </div>
  );
}
