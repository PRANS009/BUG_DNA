"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  Dna,
  FolderGit2,
  GitPullRequest,
  LayoutDashboard,
  LogOut,
  Menu,
  Network,
  ScanSearch,
  Settings,
  X,
} from "lucide-react";
import { getStoredToken, setStoredToken } from "@/lib/api";
import { useEffect, useState } from "react";

const NAV_ITEMS = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/bug-memory", label: "Bug Memory", icon: Activity },
  { href: "/projects", label: "Projects", icon: FolderGit2 },
  { href: "/scanner", label: "Quick Scan", icon: ScanSearch },
  { href: "/dependencies", label: "Dependencies", icon: Network },
  { href: "/github", label: "PR Guardian", icon: GitPullRequest },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function AppShell({
  title,
  subtitle,
  headerActions,
  children,
}: {
  title: string;
  subtitle?: string;
  headerActions?: React.ReactNode;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const [hasToken, setHasToken] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    setHasToken(Boolean(getStoredToken()));
  }, []);

  const handleLogout = () => {
    setStoredToken(null);
    setHasToken(false);
    router.push("/login");
  };

  return (
    <div className="flex min-h-screen bg-canvas text-slate-900">
      <aside className="hidden w-56 shrink-0 flex-col border-r border-slate-200/80 bg-navigation p-4 md:flex">
        <Link href="/" className="mb-6 flex items-center gap-2.5 rounded-lg px-1">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-violet-100 text-violet-ink">
            <Dna className="h-4 w-4" aria-hidden="true" />
          </div>
          <div>
            <p className="text-sm font-semibold tracking-tight">BugDNA AI</p>
            <p className="text-[11px] text-slate-600">Code Intelligence</p>
          </div>
        </Link>

        <nav className="flex-1 space-y-1" aria-label="Primary navigation">
          {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
            const active = pathname === href || pathname.startsWith(href + "/");
            return (
              <Link
                key={href}
                href={href}
                className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                  active
                    ? "bg-violet-100 text-violet-900"
                    : "text-slate-700 hover:bg-slate-200/60 hover:text-slate-900"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                {label}
              </Link>
            );
          })}
        </nav>

        <div className="border-t border-slate-200 pt-4">
          {hasToken ? (
            <button
              onClick={handleLogout}
              className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-slate-700 hover:bg-slate-200/60 hover:text-slate-900"
            >
              <LogOut className="h-4 w-4" aria-hidden="true" />
              Sign out
            </button>
          ) : (
            <Link
              href="/login"
              className="flex items-center justify-center gap-2.5 rounded-lg bg-violet-700 px-3 py-2 text-sm font-medium text-white hover:bg-violet-800"
            >
              <Activity className="h-4 w-4" aria-hidden="true" />
              Sign in
            </Link>
          )}
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex items-center justify-between border-b border-slate-200/80 bg-navigation px-4 py-3 md:hidden">
          <Link href="/" className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#7C5CFC]/20 text-violet-ink">
              <Dna className="h-4 w-4" aria-hidden="true" />
            </div>
            <span className="text-sm font-semibold">BugDNA AI</span>
          </Link>
          <button
            type="button"
            onClick={() => setMobileOpen((v) => !v)}
            aria-label={mobileOpen ? "Close navigation menu" : "Open navigation menu"}
            aria-expanded={mobileOpen}
            className="rounded-lg border border-slate-300 p-2 text-slate-800 hover:bg-slate-200"
          >
            {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
          </button>
        </div>

        {mobileOpen && (
          <nav
            className="border-b border-slate-200 bg-navigation px-4 py-3 space-y-1 md:hidden"
            aria-label="Mobile navigation"
          >
            {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
              const active = pathname === href || pathname.startsWith(href + "/");
              return (
                <Link
                  key={href}
                  href={href}
                  onClick={() => setMobileOpen(false)}
                  className={`flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium ${
                    active
                      ? "bg-[#7C5CFC]/20 text-slate-900"
                      : "text-slate-700 hover:bg-slate-200/60"
                  }`}
                >
                  <Icon className="h-4 w-4" aria-hidden="true" />
                  {label}
                </Link>
              );
            })}
            <div className="pt-2 border-t border-slate-200">
              {hasToken ? (
                <button
                  onClick={handleLogout}
                  className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-slate-700 hover:bg-slate-200"
                >
                  <LogOut className="h-4 w-4" aria-hidden="true" />
                  Sign out
                </button>
              ) : (
                <Link
                  href="/login"
                  onClick={() => setMobileOpen(false)}
                  className="block rounded-lg bg-violet-700 px-3 py-2 text-center text-sm font-medium text-white"
                >
                  Sign in
                </Link>
              )}
            </div>
          </nav>
        )}

        <header className="border-b border-slate-200/80 bg-navigation/60 px-4 py-3.5 sm:px-6">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0">
              <h1 className="text-lg font-semibold tracking-tight">{title}</h1>
              {subtitle && (
                <p className="mt-0.5 text-xs text-slate-600">{subtitle}</p>
              )}
            </div>
            {headerActions && (
              <div className="flex flex-wrap items-center gap-2.5">
                {headerActions}
              </div>
            )}
          </div>
        </header>
        <main className="min-w-0 flex-1 p-4 sm:p-6">{children}</main>
      </div>
    </div>
  );
}
