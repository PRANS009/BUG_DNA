"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { AppShell } from "@/components/AppShell";
import { api } from "@/lib/api";
import type { DashboardSummary, Severity } from "@/types/bugdna";
import { AlertTriangle, CheckCircle2, FolderGit2, Repeat, ShieldAlert } from "lucide-react";

const SEVERITY_COLORS: Record<Severity, string> = {
  critical: "#EF4444",
  high: "#F59E0B",
  medium: "#22D3EE",
  low: "#7C5CFC",
  informational: "#64748B",
};

export default function DashboardPage() {
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api
      .dashboardSummary()
      .then(setData)
      .catch((err) =>
        setError(err instanceof Error ? err.message : "Failed to load dashboard")
      )
      .finally(() => setLoading(false));
  }, []);

  return (
    <AppShell
      title="Debugging Intelligence Dashboard"
      subtitle="Live metrics computed from persisted scans and deduplicated BugDNA fingerprints"
    >
      {loading && <p className="text-sm text-slate-400">Loading dashboard metrics...</p>}

      {error && (
        <div className="rounded-xl border border-slate-800 bg-[#121A2B] p-6">
          <p className="text-sm text-[#F59E0B]">{error}</p>
          <p className="mt-2 text-sm text-slate-400">
            Sign in to view your persisted projects, or launch an immediate local scan.
          </p>
          <div className="mt-4 flex gap-3">
            <Link
              href="/login"
              className="rounded-lg bg-[#7C5CFC] px-4 py-2 text-sm font-medium text-white"
            >
              Sign in
            </Link>
            <Link
              href="/scanner"
              className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-200"
            >
              Open Code Scanner
            </Link>
          </div>
        </div>
      )}

      {data && (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <MetricCard
              label="Code Health Score"
              value={data.total_scans ? `${data.code_health_score}%` : "Awaiting scan"}
              icon={<CheckCircle2 className="h-5 w-5 text-[#22C55E]" />}
            />
            <MetricCard
              label="Total Projects"
              value={data.total_projects}
              icon={<FolderGit2 className="h-5 w-5 text-[#22D3EE]" />}
            />
            <MetricCard
              label="Open Findings"
              value={data.open_findings}
              icon={<AlertTriangle className="h-5 w-5 text-[#F59E0B]" />}
            />
            <MetricCard
              label="Critical / High"
              value={data.critical_findings + data.high_findings}
              icon={<ShieldAlert className="h-5 w-5 text-[#EF4444]" />}
            />
            <MetricCard
              label="Recurring Patterns"
              value={data.recurring_findings}
              icon={<Repeat className="h-5 w-5 text-[#7C5CFC]" />}
            />
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <div className="rounded-xl border border-slate-800 bg-[#121A2B] p-5">
              <h2 className="mb-4 text-sm font-semibold text-slate-200">
                Open Findings by Severity
              </h2>
              <div className="space-y-3">
                {(Object.keys(SEVERITY_COLORS) as Severity[]).map((sev) => {
                  const count = data.severity_distribution[sev] ?? 0;
                  const pct =
                    data.open_findings > 0
                      ? Math.round((count / data.open_findings) * 100)
                      : 0;
                  return (
                    <div key={sev} className="space-y-1">
                      <div className="flex justify-between text-xs capitalize text-slate-300">
                        <span>{sev}</span>
                        <span>{count}</span>
                      </div>
                      <div className="h-2 w-full overflow-hidden rounded-full bg-[#0B1020]">
                        <div
                          className="h-full rounded-full transition-all"
                          style={{
                            width: `${pct}%`,
                            backgroundColor: SEVERITY_COLORS[sev],
                          }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-[#121A2B] p-5">
              <h2 className="mb-4 text-sm font-semibold text-slate-200">
                Recent Scan Sessions
              </h2>
              {data.recent_scans.length === 0 ? (
                <div className="rounded-lg border border-dashed border-slate-700 p-6 text-center">
                  <p className="text-sm text-slate-400">
                    No persisted scans yet. Create a project and run your first scan.
                  </p>
                  <Link
                    href="/projects"
                    className="mt-3 inline-block rounded-lg bg-[#7C5CFC] px-4 py-2 text-xs font-medium text-white"
                  >
                    Go to Projects
                  </Link>
                </div>
              ) : (
                <ul className="divide-y divide-slate-800">
                  {data.recent_scans.map((scan) => (
                    <li
                      key={scan.id}
                      className="flex items-center justify-between py-2.5 text-sm"
                    >
                      <div>
                        <p className="font-mono text-xs text-[#22D3EE]">
                          {scan.id.slice(0, 8)}...
                        </p>
                        <p className="text-xs text-slate-400">
                          {new Date(scan.started_at).toLocaleString()}
                        </p>
                      </div>
                      <div className="text-right text-xs text-slate-300">
                        <span className="capitalize">{scan.status}</span> ·{" "}
                        {scan.summary.parsed_files} files
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}

function MetricCard({
  label,
  value,
  icon,
}: {
  label: string;
  value: string | number;
  icon: React.ReactNode;
}) {
  return (
    <div className="rounded-xl border border-slate-800 bg-[#121A2B] p-4">
      <div className="flex items-center justify-between">
        <span className="text-xs text-slate-400">{label}</span>
        {icon}
      </div>
      <p className="mt-2 text-2xl font-semibold tracking-tight">{value}</p>
    </div>
  );
}
