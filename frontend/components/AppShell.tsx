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
  Network,
  ScanSearch,
  Settings,
} from "lucide-react";
import { api, getStoredToken, setStoredToken } from "@/lib/api";
import { useEffect, useState } from "react";

const NAV_ITEMS = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/projects", label: "Projects", icon: FolderGit2 },
  { href: "/scanner", label: "Code Scanner", icon: ScanSearch },
  { href: "/dependencies", label: "Dependencies", icon: Network },
  { href: "/github", label: "PR Guardian", icon: GitPullRequest },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function AppShell({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: string;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const [hasToken, setHasToken] = useState(false);

  useEffect(() => {
    setHasToken(Boolean(getStoredToken()));
  }, []);

  const handleLogout = async () => {
    try {
      await api.logout();
    } catch {
      // Clear the browser session even when the server is offline.
    }
    setStoredToken(null);
    setHasToken(false);
    router.push("/login");
  };

  return (
    <div className="flex min-h-screen bg-[#0B1020] text-[#F3F5FA]">
      <aside className="hidden w-64 shrink-0 flex-col border-r border-slate-800/80 bg-[#0E1426] p-5 md:flex">
        <Link href="/" className="mb-8 flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#7C5CFC]/20 text-[#7C5CFC]">
            <Dna className="h-5 w-5" />
          </div>
          <div>
            <p className="text-sm font-semibold tracking-tight">BugDNA AI</p>
            <p className="text-[11px] text-[#22D3EE]">Code Intelligence</p>
          </div>
        </Link>

        <nav className="flex-1 space-y-1">
          {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
            const active = pathname === href || pathname.startsWith(href + "/");
            return (
              <Link
                key={href}
                href={href}
                className={`flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition ${
                  active
                    ? "bg-[#7C5CFC]/20 text-white"
                    : "text-slate-400 hover:bg-slate-800/60 hover:text-slate-100"
                }`}
              >
                <Icon className="h-4 w-4" />
                {label}
              </Link>
            );
          })}
        </nav>

        <div className="border-t border-slate-800 pt-4">
          {hasToken ? (
            <button
              onClick={handleLogout}
              className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-slate-400 hover:bg-slate-800/60 hover:text-white"
            >
              <LogOut className="h-4 w-4" />
              Sign out
            </button>
          ) : (
            <Link
              href="/login"
              className="flex items-center gap-2.5 rounded-lg bg-[#7C5CFC] px-3 py-2 text-center text-sm font-medium text-white hover:bg-[#6D4AF5]"
            >
              <Activity className="h-4 w-4" />
              Sign in
            </Link>
          )}
        </div>
      </aside>

      <div className="flex flex-1 flex-col">
        <header className="flex items-center justify-between border-b border-slate-800/80 bg-[#0E1426]/60 px-6 py-4">
          <div>
            <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
            {subtitle && <p className="text-sm text-slate-400">{subtitle}</p>}
          </div>
          <div className="flex items-center gap-3 text-xs text-slate-400">
            <Link
              href="/scanner"
              className="rounded-lg bg-[#7C5CFC] px-3.5 py-2 font-medium text-white hover:bg-[#6D4AF5]"
            >
              New Scan
            </Link>
          </div>
        </header>
        <nav aria-label="Mobile navigation" className="flex flex-wrap gap-3 border-b border-slate-800 px-5 py-3 text-sm md:hidden">
          {NAV_ITEMS.map(({href, label}) => <Link key={href} href={href} className="text-slate-300">{label}</Link>)}
          {hasToken && <button onClick={handleLogout}>Sign out</button>}
        </nav>
        <main className="flex-1 p-6">{children}</main>
      </div>
    </div>
  );
}
