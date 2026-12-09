"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { SeverityBadge } from "@/components/SeverityBadge";
import { api } from "@/lib/api";
import type { Finding, ScanReport } from "@/types/bugdna";
import { ArrowUpRight, CheckCircle2, Play, Search } from "lucide-react";

const COLLECT_EXAMPLE = `def collect(item, items=[]):
    items.append(item)
    return items`;

function ScannerContent() {
  const searchParams = useSearchParams();
  const isExample = searchParams.get("example") === "collect";

  const [mode, setMode] = useState<"directory" | "snippet">(
    isExample ? "snippet" : "directory"
  );
  const [projectPath, setProjectPath] = useState("");
  const [snippetCode, setSnippetCode] = useState(
    isExample ? COLLECT_EXAMPLE : ""
  );
  const [snippetFilename] = useState("collect.py");
  const [report, setReport] = useState<ScanReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [severityFilter, setSeverityFilter] = useState("all");

  useEffect(() => {
    if (isExample) {
      setMode("snippet");
      setSnippetCode((prev) => prev || COLLECT_EXAMPLE);
    }
  }, [isExample]);

  const runDirectoryScan = async (e: React.FormEvent) => {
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

  const runSnippetScan = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!snippetCode.trim()) {
      setError("Enter Python code to scan.");
      return;
    }
    setLoading(true);
    try {
      const res = await api.scanSnippet(snippetCode, snippetFilename);
      setReport(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Snippet scan failed");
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
      subtitle="Run AST parsing, static bug detection, and BugDNA fingerprinting without executing code"
    >
      <div className="mb-4 flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => {
            setMode("snippet");
            setError(null);
          }}
          className={`rounded-lg border px-3.5 py-2 text-sm font-medium ${
            mode === "snippet"
              ? "border-violet-600 bg-violet-50 text-violet-800"
              : "border-slate-300 bg-surface text-slate-700 hover:border-slate-400"
          }`}
        >
          Python Snippet
        </button>
        <button
          type="button"
          onClick={() => {
            setMode("directory");
            setError(null);
          }}
          className={`rounded-lg border px-3.5 py-2 text-sm font-medium ${
            mode === "directory"
              ? "border-violet-600 bg-violet-50 text-violet-800"
              : "border-slate-300 bg-surface text-slate-700 hover:border-slate-400"
          }`}
        >
          Local Directory
        </button>
      </div>

      {mode === "snippet" ? (
        <form
          onSubmit={runSnippetScan}
          className="space-y-3 rounded-xl border border-slate-200 bg-surface p-5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label
              htmlFor="snippet-editor"
              className="text-sm font-medium text-slate-800"
            >
              Python snippet (<span className="font-mono">{snippetFilename}</span>)
            </label>
            <span className="text-xs text-slate-600">
              Statically parsed only — submitted code is never executed.
            </span>
          </div>
          <textarea
            id="snippet-editor"
            rows={7}
            value={snippetCode}
            onChange={(e) => setSnippetCode(e.target.value)}
            placeholder="def example(x=[]):&#10;    return x"
            className="w-full rounded-lg border border-slate-300 bg-canvas p-3.5 font-mono text-sm text-slate-900 focus:border-[#7C5CFC] focus:outline-none"
          />
          <div className="flex flex-wrap items-center justify-between gap-3">
            <button
              type="button"
              onClick={() => {
                setSnippetCode(COLLECT_EXAMPLE);
                setError(null);
              }}
              className="text-xs font-medium text-violet-800 hover:underline"
            >
              Reset to example
            </button>
            <button
              type="submit"
              disabled={loading}
              className="inline-flex items-center justify-center gap-2 rounded-lg bg-violet-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-violet-800 disabled:opacity-60"
            >
              <Play className="h-4 w-4" aria-hidden="true" />
              {loading ? "Scanning..." : "Run scan"}
            </button>
          </div>
        </form>
      ) : (
        <form
          onSubmit={runDirectoryScan}
          className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-surface p-5 sm:flex-row"
        >
          <input
            required
            aria-label="Authorized project directory path"
            value={projectPath}
            onChange={(e) => setProjectPath(e.target.value)}
            placeholder="/authorized/workspace/project"
            className="flex-1 rounded-lg border border-slate-300 bg-canvas px-3.5 py-2.5 font-mono text-sm text-slate-900 focus:border-[#7C5CFC] focus:outline-none"
          />
          <button
            type="submit"
            disabled={loading}
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-violet-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-violet-800 disabled:opacity-60"
          >
            <Play className="h-4 w-4" aria-hidden="true" />
            {loading ? "Scanning..." : "Run AST Scan"}
          </button>
        </form>
      )}

      {error && (
        <div
          role="alert"
          className="mt-4 rounded-lg border border-[#EF4444]/40 bg-[#EF4444]/10 p-3 text-sm text-red-800"
        >
          {error}
        </div>
      )}

      {report && (
        <div className="mt-6 space-y-6">
          <div className="grid gap-4 sm:grid-cols-4">
            <Stat label="Scan Status" value={report.status} />
            <Stat
              label="Parsed Files"
              value={`${report.summary.parsed_files} / ${report.summary.total_files}`}
            />
            <Stat
              label="Functions / Classes"
              value={`${report.summary.total_functions} / ${report.summary.total_classes}`}
            />
            <Stat label="Detected Findings" value={allFindings.length} />
          </div>

          {report.errors.length > 0 && (
            <div
              role="alert"
              className="rounded-xl border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950"
            >
              <p className="font-semibold">Parser diagnostics</p>
              <ul className="mt-1 space-y-1 font-mono text-xs">
                {report.errors.map((err, i) => (
                  <li key={i}>
                    {err.path}
                    {err.line ? `:${err.line}` : ""}: {err.message}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="rounded-xl border border-slate-200 bg-surface p-5">
            {allFindings.length > 0 && (
              <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="relative flex-1 max-w-sm">
                  <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-600" />
                  <input
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Filter by rule, title, or file..."
                    className="w-full rounded-lg border border-slate-300 bg-canvas pl-9 pr-3 py-2 text-sm"
                  />
                </div>
                <div className="flex items-center gap-3">
                  <select
                    value={severityFilter}
                    onChange={(e) => setSeverityFilter(e.target.value)}
                    className="rounded-lg border border-slate-300 bg-canvas px-3 py-2 text-sm"
                  >
                    <option value="all">All severities</option>
                    <option value="critical">Critical</option>
                    <option value="high">High</option>
                    <option value="medium">Medium</option>
                    <option value="low">Low</option>
                  </select>
                  {mode === "directory" && (
                    <Link
                      href={`/dependencies?scanId=${report.scan_id}`}
                      className="rounded-lg border border-[#22D3EE]/40 bg-[#22D3EE]/10 px-3 py-2 text-xs font-medium text-cyan-800"
                    >
                      View Dependency Graph
                    </Link>
                  )}
                </div>
              </div>
            )}

            {filtered.length === 0 ? (
              <div className="flex items-center justify-center gap-2 py-6 text-sm text-emerald-800">
                <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                <span>
                  {report.errors.length > 0
                    ? "Fix the syntax error above and run the scan again."
                    : "No issues detected in this scan."}
                </span>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-slate-200 text-xs text-slate-600">
                    <tr>
                      <th className="py-2.5 pr-4">Rule</th>
                      <th className="py-2.5 pr-4">Finding &amp; Fix Guidance</th>
                      <th className="py-2.5 pr-4">Severity</th>
                      <th className="py-2.5 pr-4">Location</th>
                      <th className="py-2.5 pr-4">Lifecycle</th>
                      {mode === "directory" && <th className="py-2.5">Inspect</th>}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200/70">
                    {filtered.map((f) => (
                      <tr key={f.occurrence_id} className="hover:bg-slate-200/30">
                        <td className="py-3 pr-4 font-mono text-xs text-cyan-800">
                          {f.rule_id}
                        </td>
                        <td className="py-3 pr-4">
                          <p className="font-medium text-slate-900">{f.title}</p>
                          <p className="text-xs text-slate-600">{f.evidence}</p>
                          <p className="mt-1 text-xs text-violet-800">
                            Fix: {f.recommendation}
                          </p>
                        </td>
                        <td className="py-3 pr-4">
                          <SeverityBadge severity={f.severity} />
                        </td>
                        <td className="py-3 pr-4 font-mono text-xs text-slate-700">
                          {f.path}:{f.line}
                        </td>
                        <td className="py-3 pr-4 text-xs capitalize text-slate-700">
                          {f.lifecycle} ({f.historical_occurrences})
                        </td>
                        {mode === "directory" && (
                          <td className="py-3">
                            <Link
                              href={`/findings/${report.scan_id}/${f.occurrence_id}`}
                              className="inline-flex items-center gap-1 text-xs font-medium text-violet-ink hover:underline"
                            >
                              Debug <ArrowUpRight className="h-3.5 w-3.5" />
                            </Link>
                          </td>
                        )}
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

export default function ScannerPage() {
  return (
    <Suspense
      fallback={
        <AppShell title="Smart Python Code Scanner">
          <p className="text-sm text-slate-600">Loading scanner…</p>
        </AppShell>
      }
    >
      <ScannerContent />
    </Suspense>
  );
}

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-surface p-4">
      <p className="text-xs text-slate-600">{label}</p>
      <p className="mt-1 text-xl font-semibold capitalize">{value}</p>
    </div>
  );
}
