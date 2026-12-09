"use client";

import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { SeverityBadge } from "@/components/SeverityBadge";
import { api, getStoredToken } from "@/lib/api";
import type {
  DashboardSummary,
  Project,
  SavedFinding,
  SavedScan,
  ScanComparison,
  Severity,
} from "@/types/bugdna";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Dna,
  FileCode2,
  FolderPlus,
  History,
  Play,
  RefreshCw,
  RotateCcw,
} from "lucide-react";

const SEVERITY_RANK: Record<Severity, number> = {
  critical: 0,
  high: 1,
  medium: 2,
  low: 3,
  informational: 4,
};

function classifyError(message: string): {
  kind: "auth" | "unauthorized_path" | "network" | "other";
  text: string;
} {
  const lower = message.toLowerCase();
  if (
    lower.includes("authentication") ||
    lower.includes("expired") ||
    lower.includes("401") ||
    lower.includes("user account unavailable")
  ) {
    return { kind: "auth", text: "Your session has expired or is not signed in." };
  }
  if (lower.includes("authorized") || lower.includes("403")) {
    return {
      kind: "unauthorized_path",
      text: `${message}. Local scans require the project directory to be inside SCANNER_AUTHORIZED_ROOTS.`,
    };
  }
  if (
    lower.includes("failed to fetch") ||
    lower.includes("network") ||
    lower.includes("unreachable")
  ) {
    return {
      kind: "network",
      text: "The BugDNA backend is temporarily unavailable. Check that the API server is running and retry.",
    };
  }
  return { kind: "other", text: message };
}

function SampleScanPreview() {
  return (
    <figure className="min-w-0 overflow-hidden rounded-xl border border-slate-200 bg-canvas/60">
      <figcaption className="flex items-center justify-between gap-2 border-b border-slate-200 bg-surface px-4 py-2.5 text-xs">
        <span className="flex items-center gap-2 font-semibold text-slate-800">
          <FileCode2 className="h-3.5 w-3.5 text-violet-ink" aria-hidden="true" />
          Sample scan
        </span>
        <span className="font-mono text-slate-600">collect.py</span>
      </figcaption>
      <div className="overflow-x-auto bg-white px-3 py-3 font-mono text-xs leading-6 text-slate-800">
        <div className="flex gap-3 bg-amber-50/90 px-2 py-0.5">
          <span className="w-4 select-none text-right text-slate-400">1</span>
          <span>
            <span className="text-violet-800">def</span> collect(item, items=
            <mark className="rounded bg-amber-200 px-0.5 text-amber-950">[]</mark>):
          </span>
        </div>
        <div className="flex gap-3 px-2 py-0.5">
          <span className="w-4 select-none text-right text-slate-400">2</span>
          <span className="pl-4">items.append(item)</span>
        </div>
        <div className="flex gap-3 px-2 py-0.5">
          <span className="w-4 select-none text-right text-slate-400">3</span>
          <span className="pl-4">
            <span className="text-violet-800">return</span> items
          </span>
        </div>
      </div>
      <div className="border-t border-slate-200 bg-surface px-4 py-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="font-semibold text-slate-900">
            <span className="mr-1.5 rounded bg-violet-100 px-1.5 py-0.5 font-mono text-[11px] text-violet-800">
              BD101
            </span>
            Mutable default argument
          </p>
          <Link
            href="/scanner?example=collect"
            className="font-medium text-violet-800 hover:underline"
          >
            Try this example →
          </Link>
        </div>
        <p className="mt-1.5 leading-5 text-slate-600">
          Calls that omit <code>items</code> share one list. Use <code>None</code> as the default and create a fresh list inside the function.
        </p>
      </div>
    </figure>
  );
}

function DashboardContent() {
  const router = useRouter();
  const searchParams = useSearchParams();

  const [signedOut, setSignedOut] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [announcement, setAnnouncement] = useState("");

  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [scans, setScans] = useState<SavedScan[]>([]);
  const [findings, setFindings] = useState<SavedFinding[]>([]);
  const [comparison, setComparison] = useState<ScanComparison | null>(null);
  const [scanning, setScanning] = useState(false);
  const [bugMemoryPreview, setBugMemoryPreview] = useState<{
    projectName: string;
    incidentTitle: string;
    verdict: string;
    candidateLabel: string;
  } | null>(null);

  useEffect(() => {
    api
      .bugMemoryDemo()
      .then((res) => {
        const proj = res.project as { name?: string } | undefined;
        const mem = res.memory as { incident_title?: string } | undefined;
        const run = res.check_run as
          | { verdict?: string; candidate_label?: string }
          | undefined;
        if (proj?.name && mem?.incident_title && run?.verdict) {
          setBugMemoryPreview({
            projectName: proj.name,
            incidentTitle: mem.incident_title,
            verdict: run.verdict,
            candidateLabel: run.candidate_label || "",
          });
        }
      })
      .catch(() => {
        // optional preview
      });
  }, []);

  const selectedProjectId = searchParams.get("project") ?? "";

  const updateProjectParam = useCallback(
    (projectId: string) => {
      const next = new URLSearchParams(searchParams.toString());
      if (projectId) next.set("project", projectId);
      else next.delete("project");
      const qs = next.toString();
      router.replace(qs ? `/dashboard?${qs}` : "/dashboard", { scroll: false });
    },
    [router, searchParams]
  );

  const loadWorkspace = useCallback(async () => {
    if (!getStoredToken()) {
      setSignedOut(true);
      setLoading(false);
      return;
    }
    setSignedOut(false);
    setLoading(true);
    setError(null);
    try {
      const [sum, projs] = await Promise.all([
        api.dashboardSummary(),
        api.listProjects(),
      ]);
      setSummary(sum);
      setProjects(projs);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dashboard");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadWorkspace();
  }, [loadWorkspace]);

  const activeProject = useMemo(() => {
    if (!projects.length) return null;
    return projects.find((p) => p.id === selectedProjectId) ?? projects[0];
  }, [projects, selectedProjectId]);

  useEffect(() => {
    if (!activeProject) {
      setScans([]);
      setFindings([]);
      setComparison(null);
      return;
    }
    let cancelled = false;
    api
      .projectScans(activeProject.id)
      .then(async (projectScans) => {
        if (cancelled) return;
        setScans(projectScans);
        if (!projectScans.length) {
          setFindings([]);
          setComparison(null);
          return;
        }
        const latest = projectScans[0];
        const [scanFindings, comp] = await Promise.all([
          api.savedFindings(latest.id, 0),
          projectScans.length >= 2
            ? api
                .compareScans(
                  activeProject.id,
                  projectScans[1].id,
                  projectScans[0].id
                )
                .catch(() => null)
            : Promise.resolve(null),
        ]);
        if (!cancelled) {
          setFindings(scanFindings);
          setComparison(comp);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load project scans");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [activeProject]);

  const latestScan = scans[0] ?? null;

  const handleRunScan = async () => {
    if (!activeProject || scanning) return;
    setScanning(true);
    setError(null);
    setAnnouncement(`Starting saved scan for ${activeProject.name}`);
    try {
      const created = await api.scanProject(activeProject.id);
      setAnnouncement(`Scan completed for ${activeProject.name}`);
      router.push(`/projects/${activeProject.id}?scan=${created.id}`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Scan failed";
      setError(msg);
      setAnnouncement(`Scan failed: ${msg}`);
    } finally {
      setScanning(false);
    }
  };

  const sortedFindings = useMemo(
    () =>
      [...findings].sort(
        (a, b) => SEVERITY_RANK[a.severity] - SEVERITY_RANK[b.severity]
      ),
    [findings]
  );

  const errInfo = error ? classifyError(error) : null;

  return (
    <AppShell title="Dashboard">
      <div role="status" aria-live="polite" className="sr-only">
        {announcement}
      </div>

      {/* Prominent Bug Memory Demo & Latest Check Card */}
      <section className="mb-6 rounded-xl border border-violet-200 bg-surface p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-full bg-violet-100 px-2.5 py-0.5 text-xs font-semibold text-violet-900">
                Bug Memory
              </span>
              {bugMemoryPreview && (
                <span className="text-xs text-slate-600">
                  {bugMemoryPreview.projectName} · {bugMemoryPreview.incidentTitle}
                </span>
              )}
            </div>
            <h2 className="text-base font-semibold text-slate-900">
              Catch regressions of previously fixed bugs
            </h2>
            <p className="text-xs text-slate-600">
              {bugMemoryPreview
                ? `Latest check (${bugMemoryPreview.candidateLabel}): ${
                    bugMemoryPreview.verdict === "regression_confirmed"
                      ? "Regression confirmed (expected \"0\", actual blank)"
                      : bugMemoryPreview.verdict
                  }`
                : "Run the bundled Order Export regression check with zero login or API keys."}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2.5">
            <Link
              href="/bug-memory"
              className="inline-flex items-center gap-1.5 rounded-lg bg-violet-700 px-4 py-2 text-sm font-medium text-white hover:bg-violet-800"
            >
              Try regression demo
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
            <Link
              href="/bug-memory"
              className="rounded-lg border border-slate-300 bg-canvas px-3.5 py-2 text-xs font-medium text-slate-800 hover:bg-slate-100"
            >
              Open evidence
            </Link>
          </div>
        </div>
      </section>

      {/* Signed-out state */}
      {signedOut && (
        <section className="mx-auto max-w-2xl rounded-xl border border-slate-200 bg-surface p-6 sm:p-8">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-violet-100 text-violet-ink">
              <Dna className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <h2 className="text-lg font-semibold">Sign in to scan a project</h2>
              <p className="text-sm text-slate-600">
                Save scan history, compare changes across commits, and track BugDNA fingerprints.
              </p>
            </div>
          </div>
          <div className="mt-6 flex flex-wrap items-start gap-3">
            <Link
              href="/login"
              className="rounded-lg bg-violet-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-violet-800"
            >
              Sign in to scan a project
            </Link>
            <Link
              href="/register"
              className="rounded-lg border border-slate-300 px-4 py-2.5 text-sm font-medium text-slate-800 hover:border-slate-400"
            >
              Create account
            </Link>
            <div className="flex flex-col">
              <Link
                href="/scanner"
                className="rounded-lg border border-slate-200 bg-canvas px-4 py-2.5 text-sm font-medium text-violet-800 hover:border-violet-300"
              >
                Quick local scan
              </Link>
              <span className="mt-1 text-[11px] text-slate-600">
                Quick scan results aren’t added to your dashboard history.
              </span>
            </div>
          </div>
        </section>
      )}

      {/* Contextual Error Banner */}
      {!signedOut && errInfo && (
        <div
          role="alert"
          className="mb-6 flex flex-col gap-3 rounded-xl border border-[#EF4444]/40 bg-[#EF4444]/10 p-4 sm:flex-row sm:items-center sm:justify-between"
        >
          <div className="flex items-start gap-2.5 text-sm text-red-800">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{errInfo.text}</span>
          </div>
          <div className="flex shrink-0 gap-2">
            {errInfo.kind === "auth" && (
              <Link
                href="/login"
                className="rounded-lg bg-violet-700 px-3.5 py-1.5 text-xs font-medium text-white"
              >
                Sign in
              </Link>
            )}
            {errInfo.kind === "network" && (
              <button
                type="button"
                onClick={loadWorkspace}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-surface px-3.5 py-1.5 text-xs font-medium text-slate-900 hover:border-slate-400"
              >
                <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                Retry
              </button>
            )}
          </div>
        </div>
      )}

      {!signedOut && loading && (
        <div className="space-y-4">
          <div className="h-36 animate-pulse rounded-xl bg-surface" />
          <div className="h-44 animate-pulse rounded-xl bg-surface" />
        </div>
      )}

      {/* First-time experience: No projects */}
      {!signedOut && !loading && projects.length === 0 && !error && (
        <section className="rounded-2xl border border-slate-200 bg-surface p-6 shadow-sm sm:p-8">
          <div className="grid items-center gap-8 lg:grid-cols-2">
            <div>
              <h2 className="text-2xl font-semibold tracking-tight text-slate-900">
                Start your first project scan
              </h2>
              <p className="mt-2.5 max-w-md text-sm leading-6 text-slate-600">
                Create a project to save scan history, track BugDNA fingerprints, and compare findings across scans.
              </p>
              <div className="mt-6 flex flex-col items-start gap-3">
                <Link
                  href="/projects"
                  className="inline-flex items-center gap-2 rounded-lg bg-violet-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-violet-800"
                >
                  <FolderPlus className="h-4 w-4" aria-hidden="true" />
                  Create project
                </Link>
                <div>
                  <Link
                    href="/scanner"
                    className="text-sm font-medium text-violet-800 hover:underline"
                  >
                    Quick local scan
                  </Link>
                  <p className="mt-0.5 text-xs text-slate-600">
                    Quick scan results aren’t added to your dashboard history.
                  </p>
                </div>
              </div>
            </div>
            <SampleScanPreview />
          </div>
        </section>
      )}

      {/* Returning-user experience */}
      {!signedOut && !loading && activeProject && (
        <div className="space-y-6">
          {/* Single compact Project + Scan bar */}
          <div className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-surface p-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex flex-wrap items-center gap-2.5">
              <label
                htmlFor="dashboard-project-select"
                className="text-xs font-medium text-slate-600"
              >
                Project
              </label>
              <select
                id="dashboard-project-select"
                value={activeProject.id}
                onChange={(e) => updateProjectParam(e.target.value)}
                className="max-w-[240px] truncate rounded-lg border border-slate-300 bg-canvas px-3 py-1.5 text-sm font-medium text-slate-900"
              >
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
              {activeProject.local_path && (
                <span className="hidden truncate font-mono text-xs text-slate-600 md:inline">
                  {activeProject.local_path}
                </span>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                onClick={handleRunScan}
                disabled={scanning}
                className="inline-flex items-center gap-2 rounded-lg bg-violet-700 px-4 py-2 text-sm font-medium text-white hover:bg-violet-800 disabled:opacity-60"
              >
                <Play className="h-4 w-4" aria-hidden="true" />
                {scanning
                  ? "Scanning…"
                  : scans.length === 0
                  ? "Run first scan"
                  : "Scan project"}
              </button>
              <Link
                href="/scanner"
                className="text-xs font-medium text-slate-600 hover:text-violet-800 hover:underline"
              >
                Quick local scan
              </Link>
            </div>
          </div>

          {/* Project has no scans yet */}
          {scans.length === 0 ? (
            <section className="rounded-xl border border-slate-200 bg-surface p-6">
              <h2 className="text-base font-semibold text-slate-900">
                {activeProject.name} has no saved scans
              </h2>
              <p className="mt-1 text-sm text-slate-600">
                Run the first scan to inspect AST findings and establish a baseline for future comparisons.
              </p>
              <button
                type="button"
                onClick={handleRunScan}
                disabled={scanning}
                className="mt-4 inline-flex items-center gap-2 rounded-lg bg-violet-700 px-4 py-2 text-sm font-medium text-white hover:bg-violet-800 disabled:opacity-60"
              >
                <Play className="h-4 w-4" aria-hidden="true" />
                {scanning ? "Scanning…" : "Run first scan"}
              </button>
            </section>
          ) : (
            <>
              {/* Prominent Latest Scan Card */}
              {latestScan && (
                <section
                  aria-labelledby="latest-scan-heading"
                  className="rounded-xl border border-slate-200 bg-surface p-5"
                >
                  <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
                    <div className="space-y-1">
                      <p className="text-xs font-medium text-slate-600">
                        Latest scan · {activeProject.name}
                      </p>
                      <h2
                        id="latest-scan-heading"
                        className="font-mono text-base font-semibold text-slate-900"
                      >
                        {latestScan.id.slice(0, 8)}
                      </h2>
                      <p className="text-xs text-slate-600">
                        {new Date(latestScan.started_at).toLocaleString()} ·{" "}
                        <span className="capitalize">{latestScan.status}</span> ·{" "}
                        <span className="tabular-nums">
                          {latestScan.summary.parsed_files}/{latestScan.summary.total_files}
                        </span>{" "}
                        files parsed ·{" "}
                        <span className="font-semibold text-slate-900 tabular-nums">
                          {findings.length}
                        </span>{" "}
                        findings
                      </p>
                    </div>
                    <Link
                      href={`/projects/${activeProject.id}?scan=${latestScan.id}`}
                      className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-violet-700 px-4 py-2 text-sm font-medium text-white hover:bg-violet-800"
                    >
                      View results <ArrowRight className="h-4 w-4" aria-hidden="true" />
                    </Link>
                  </div>

                  {/* Top findings from latest scan */}
                  {sortedFindings.length > 0 ? (
                    <ul className="mt-4 divide-y divide-slate-200 border-t border-slate-200 pt-2">
                      {sortedFindings.slice(0, 5).map((f) => (
                        <li key={f.id}>
                          <Link
                            href={`/findings/${latestScan.id}/${f.id}`}
                            className="group flex flex-col gap-2 py-2.5 transition hover:bg-slate-50 sm:flex-row sm:items-center sm:justify-between"
                          >
                            <div className="min-w-0 flex-1">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="font-mono text-xs font-semibold text-violet-800">
                                  {f.rule_id}
                                </span>
                                <span className="text-sm font-medium text-slate-900">
                                  {f.title}
                                </span>
                              </div>
                              <p
                                className="mt-0.5 truncate font-mono text-xs text-slate-600"
                                title={`${f.path}:${f.line}`}
                              >
                                {f.path}:{f.line}
                              </p>
                            </div>
                            <div className="flex items-center justify-between gap-3 sm:justify-end">
                              <SeverityBadge severity={f.severity} />
                              <span className="text-xs font-medium text-violet-800 group-hover:underline">
                                Inspect →
                              </span>
                            </div>
                          </Link>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="mt-4 border-t border-slate-200 pt-3 text-xs text-emerald-800">
                      Zero findings in this scan.
                    </p>
                  )}
                </section>
              )}

              {/* Comparison panel (shown only when 2+ scans support it) */}
              {scans.length >= 2 && comparison && (
                <section
                  aria-labelledby="comparison-heading"
                  className="rounded-xl border border-slate-200 bg-surface p-5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 id="comparison-heading" className="text-sm font-semibold text-slate-900">
                      Changes since previous scan
                    </h2>
                    <span className="text-xs text-slate-600">
                      {new Date(comparison.baseline.started_at).toLocaleString()} →{" "}
                      {new Date(comparison.current.started_at).toLocaleString()}
                    </span>
                  </div>

                  {comparison.coverage_complete === false && (
                    <div className="mt-3 rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950">
                      <p className="font-semibold">Comparison incomplete</p>
                      <p className="mt-0.5">
                        {comparison.coverage_note ??
                          "Unprocessed files in a partial scan are never marked resolved."}
                      </p>
                    </div>
                  )}

                  <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
                    <Link
                      href={`/projects/${activeProject.id}?compare=1&baseline=${comparison.baseline.id}&current=${comparison.current.id}&state=new`}
                      className="rounded-lg border border-slate-200 bg-canvas/50 p-3 transition hover:border-red-300"
                    >
                      <div className="flex items-center justify-between text-xs font-medium text-red-700">
                        <span>New</span>
                        <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                      </div>
                      <p className="mt-1 text-xl font-semibold tabular-nums text-slate-900">
                        {comparison.summary.new}
                      </p>
                    </Link>
                    <Link
                      href={`/projects/${activeProject.id}?compare=1&baseline=${comparison.baseline.id}&current=${comparison.current.id}&state=resolved`}
                      className="rounded-lg border border-slate-200 bg-canvas/50 p-3 transition hover:border-emerald-300"
                    >
                      <div className="flex items-center justify-between text-xs font-medium text-emerald-700">
                        <span>Resolved</span>
                        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                      </div>
                      <p className="mt-1 text-xl font-semibold tabular-nums text-slate-900">
                        {comparison.summary.resolved}
                      </p>
                    </Link>
                    <Link
                      href={`/projects/${activeProject.id}?compare=1&baseline=${comparison.baseline.id}&current=${comparison.current.id}&state=reintroduced`}
                      className="rounded-lg border border-slate-200 bg-canvas/50 p-3 transition hover:border-amber-300"
                    >
                      <div className="flex items-center justify-between text-xs font-medium text-amber-800">
                        <span>Reintroduced</span>
                        <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                      </div>
                      <p className="mt-1 text-xl font-semibold tabular-nums text-slate-900">
                        {comparison.reintroduced_count ?? 0}
                      </p>
                    </Link>
                  </div>
                </section>
              )}

              {/* Compact Recent Scans list + Account-wide Open Findings links */}
              <div className="grid gap-6 lg:grid-cols-3">
                <section
                  aria-labelledby="recent-scans-heading"
                  className="rounded-xl border border-slate-200 bg-surface p-5 lg:col-span-2"
                >
                  <div className="mb-3 flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <History className="h-4 w-4 text-violet-ink" aria-hidden="true" />
                      <h2 id="recent-scans-heading" className="text-sm font-semibold text-slate-900">
                        Recent scans
                      </h2>
                    </div>
                    <span className="text-xs text-slate-600">{activeProject.name}</span>
                  </div>
                  <ul className="divide-y divide-slate-200">
                    {scans.slice(0, 6).map((s) => (
                      <li
                        key={s.id}
                        className="flex flex-col gap-1.5 py-2.5 text-xs sm:flex-row sm:items-center sm:justify-between"
                      >
                        <div>
                          <span className="font-mono font-medium text-slate-900">
                            {s.id.slice(0, 8)}
                          </span>{" "}
                          <span className="text-slate-600">
                            · {new Date(s.started_at).toLocaleString()} · {s.status} ·{" "}
                            {s.summary.parsed_files}/{s.summary.total_files} files
                          </span>
                        </div>
                        <Link
                          href={`/projects/${activeProject.id}?scan=${s.id}`}
                          className="font-medium text-violet-800 hover:underline"
                        >
                          View results
                        </Link>
                      </li>
                    ))}
                  </ul>
                </section>

                {summary && (
                  <section className="rounded-xl border border-slate-200 bg-surface p-5 space-y-3">
                    <div className="flex items-center justify-between">
                      <h2 className="text-sm font-semibold text-slate-900">
                        Open findings
                      </h2>
                      <span className="text-[11px] text-slate-600">All projects</span>
                    </div>
                    <Link
                      href="/dashboard/findings"
                      className="flex items-center justify-between rounded-lg border border-slate-200 bg-canvas/50 px-3.5 py-2.5 text-sm hover:border-violet-300"
                    >
                      <span className="text-slate-700">All open</span>
                      <span className="font-semibold tabular-nums text-slate-900">
                        {summary.open_findings}
                      </span>
                    </Link>
                    <Link
                      href="/dashboard/findings?severity=critical,high"
                      className="flex items-center justify-between rounded-lg border border-slate-200 bg-canvas/50 px-3.5 py-2.5 text-sm hover:border-red-300"
                    >
                      <span className="text-slate-700">Critical / High</span>
                      <span className="font-semibold tabular-nums text-red-700">
                        {summary.critical_findings + summary.high_findings}
                      </span>
                    </Link>
                  </section>
                )}
              </div>
            </>
          )}
        </div>
      )}
    </AppShell>
  );
}

export default function DashboardPage() {
  return (
    <Suspense
      fallback={
        <AppShell title="Dashboard">
          <p className="text-sm text-slate-600">Loading dashboard…</p>
        </AppShell>
      }
    >
      <DashboardContent />
    </Suspense>
  );
}
