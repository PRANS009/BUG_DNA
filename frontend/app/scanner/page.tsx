"use client";

import { useState } from "react";
import Link from "next/link";
import { AppShell } from "@/components/AppShell";
import { SeverityBadge } from "@/components/SeverityBadge";
import { api } from "@/lib/api";
import type { Finding, ScanReport } from "@/types/bugdna";
import { ArrowUpRight, Play, Search } from "lucide-react";

export default function ScannerPage() {
  const [projectPath, setProjectPath] = useState("");
  const [report, setReport] = useState<ScanReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [severityFilter, setSeverityFilter] = useState("all");

  const runScan = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await api.runLocalScan(projectPath.trim());
      setReport(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Scan failed");
    } finally {
      setLoading(false);
    }
  };

  const allFindings: Finding[] =
    report?.files.flatMap((f) => f.findings) ?? [];

  const filtered = allFindings.filter((f) => {
    if (severityFilter !== "all" && f.severity !== severityFilter) return false;
    if (search.trim()) {
      const q = search.toLowerCase();
      return (
        f.title.toLowerCase().includes(q) ||
        f.rule_id.toLowerCase().includes(q) ||
        f.path.toLowerCase().includes(q)
      );
    }
    return true;
  });

  return (
    <AppShell
      title="Smart Python Code Scanner"
      subtitle="Run AST parsing, static bug detection, and BugDNA fingerprinting on an authorized workspace"
    >
      <form
        onSubmit={runScan}
        className="flex flex-col gap-3 rounded-xl border border-slate-800 bg-[#121A2B] p-5 sm:flex-row"
      >
        <input
          required
          value={projectPath}
          onChange={(e) => setProjectPath(e.target.value)}
          placeholder="/authorized/workspace/project"
          className="flex-1 rounded-lg border border-slate-700 bg-[#0B1020] px-3.5 py-2.5 font-mono text-sm text-white focus:border-[#7C5CFC] focus:outline-none"
        />
        <button
          disabled={loading}
          className="inline-flex items-center justify-center gap-2 rounded-lg bg-[#7C5CFC] px-5 py-2.5 text-sm font-medium text-white hover:bg-[#6D4AF5] disabled:opacity-60"
        >
          <Play className="h-4 w-4" />
          {loading ? "Scanning..." : "Run AST Scan"}
        </button>
      </form>

      {error && (
        <div className="mt-4 rounded-lg border border-[#EF4444]/40 bg-[#EF4444]/10 p-3 text-sm text-[#EF4444]">
          {error}
        </div>
      )}

      {report && (
        <div className="mt-6 space-y-6">
          <div className="grid gap-4 sm:grid-cols-4">
            <Stat label="Scan Status" value={report.status} />
            <Stat label="Parsed Files" value={`${report.summary.parsed_files} / ${report.summary.total_files}`} />
            <Stat label="Functions / Classes" value={`${report.summary.total_functions} / ${report.summary.total_classes}`} />
            <Stat label="Detected Findings" value={allFindings.length} />
          </div>

          <div className="rounded-xl border border-slate-800 bg-[#121A2B] p-5">
            <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="relative flex-1 max-w-sm">
                <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Filter by rule, title, or file..."
                  className="w-full rounded-lg border border-slate-700 bg-[#0B1020] pl-9 pr-3 py-2 text-sm"
                />
              </div>
              <div className="flex items-center gap-3">
                <select
                  value={severityFilter}
                  onChange={(e) => setSeverityFilter(e.target.value)}
                  className="rounded-lg border border-slate-700 bg-[#0B1020] px-3 py-2 text-sm"
                >
                  <option value="all">All severities</option>
                  <option value="critical">Critical</option>
                  <option value="high">High</option>
                  <option value="medium">Medium</option>
                  <option value="low">Low</option>
                </select>
                <Link
                  href={`/dependencies?scanId=${report.scan_id}`}
                  className="rounded-lg border border-[#22D3EE]/40 bg-[#22D3EE]/10 px-3 py-2 text-xs font-medium text-[#22D3EE]"
                >
                  View Dependency Graph
                </Link>
              </div>
            </div>

            {filtered.length === 0 ? (
              <p className="py-6 text-center text-sm text-slate-400">
                No matching findings in this scan.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-slate-800 text-xs text-slate-400">
                    <tr>
                      <th className="py-2.5 pr-4">Rule</th>
                      <th className="py-2.5 pr-4">Finding</th>
                      <th className="py-2.5 pr-4">Severity</th>
                      <th className="py-2.5 pr-4">Location</th>
                      <th className="py-2.5 pr-4">Lifecycle</th>
                      <th className="py-2.5">Inspect</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {filtered.map((f) => (
                      <tr key={f.occurrence_id} className="hover:bg-slate-800/30">
                        <td className="py-3 pr-4 font-mono text-xs text-[#22D3EE]">
                          {f.rule_id}
                        </td>
                        <td className="py-3 pr-4">
                          <p className="font-medium text-slate-100">{f.title}</p>
                          <p className="text-xs text-slate-400">{f.evidence}</p>
                        </td>
                        <td className="py-3 pr-4">
                          <SeverityBadge severity={f.severity} />
                        </td>
                        <td className="py-3 pr-4 font-mono text-xs text-slate-300">
                          {f.path}:{f.line}
                        </td>
                        <td className="py-3 pr-4 text-xs capitalize text-slate-300">
                          {f.lifecycle} ({f.historical_occurrences})
                        </td>
                        <td className="py-3">
                          <Link
                            href={`/findings/${report.scan_id}/${f.occurrence_id}`}
                            className="inline-flex items-center gap-1 text-xs font-medium text-[#7C5CFC] hover:underline"
                          >
                            Debug <ArrowUpRight className="h-3.5 w-3.5" />
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}
    </AppShell>
  );
}

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-[#121A2B] p-4">
      <p className="text-xs text-slate-400">{label}</p>
      <p className="mt-1 text-xl font-semibold capitalize">{value}</p>
    </div>
  );
}
