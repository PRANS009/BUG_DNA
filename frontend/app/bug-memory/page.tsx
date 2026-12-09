"use client";

import { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { api, getStoredToken } from "@/lib/api";
import type { Project } from "@/types/bugdna";
import {
  AlertTriangle,
  CheckCircle2,
  Copy,
  GitBranch,
  GitPullRequest,
  History,
  Play,
  Plus,
  ShieldCheck,
  Terminal,
  Wrench,
} from "lucide-react";

type DemoCandidate = {
  key: "broken" | "fixed" | "unrelated";
  label: string;
  revision: string;
  description: string;
};

type DemoResponse = {
  demo_mode: boolean;
  project: { id: string; name: string; label: string };
  memory: {
    id: string;
    status: string;
    incident_title: string;
    original_symptom: string;
    expected_behavior: string;
    input_example: string;
    source_fix_ref: string;
    regression_test_name: string;
    verify_command: string;
  };
  candidate_key: "broken" | "fixed" | "unrelated";
  candidates: DemoCandidate[];
  replay: {
    outcome: string;
    label: string;
    bad_revision: string;
    fixed_revision: string;
    entry_point: string;
    input_example: string;
    expected_output: string;
    bad_actual_output: string;
    fixed_actual_output: string;
    bad_status: string;
    fixed_status: string;
    test_command: string;
  };
  cross_path: {
    candidate_key: string;
    candidate_revision: string;
    paths: Array<{
      path_id: string;
      name: string;
      entry_point: string;
      suggestion_reason: string;
      state: string;
      baseline_status: string;
      candidate_status: string;
      verdict: string;
      headline: string;
      expected_cell: string;
      actual_cell: string;
      reason?: string;
    }>;
  };
  release_check: {
    base_revision: string;
    release_candidate_sha: string;
    summary_label: string;
    counts: {
      passed: number;
      failed: number;
      skipped: number;
      unable_to_run: number;
    };
    unchecked_paths: string[];
    items: Array<{
      id: string;
      incident_title: string;
      path_name: string;
      entry_point: string;
      bucket: string;
      verdict: string;
      expected_cell: string;
      actual_cell: string;
      headline: string;
    }>;
  };
  check_run: {
    id: string;
    candidate_label: string;
    baseline_revision: string;
    candidate_revision: string;
    baseline_status: string;
    candidate_status: string;
    verdict: string;
    test_name: string;
    expected_cell: string;
    actual_cell: string;
    expected_output: string;
    actual_output: string;
    baseline_output: string;
    reason: string;
    code_excerpt: string;
  };
  pr_preview: {
    mode: string;
    repo_full_name: string;
    pr_number: number;
    head_sha: string;
    base_sha: string;
    title: string;
    status: string;
    relevant_incident: string;
    input_used: string;
    path_tested: string;
    reproduce_command: string;
    comments_published: boolean;
    summary: string;
  };
};

type DemoFixPRResponse = {
  id: string;
  mode: string;
  published: boolean;
  status: string;
  finding_id: string;
  branch_name: string;
  base_branch: string;
  commit_sha: string;
  syntax_valid: boolean;
  tests_passed: boolean;
  before_evidence: string;
  after_evidence: string;
  diff_text: string;
  test_code: string;
  reproduction_command: string;
  pr_body: string;
};

type DraftReportResponse = {
  status: string;
  incident_title: string;
  original_symptom: string;
  input_example: string;
  observed_output: string;
  expected_behavior: string;
  clarification_question: string;
  needs_developer_input: boolean;
  regression_test_name: string;
  generated_test_code: string;
};

type SavedMemory = {
  id: string;
  project_id: string;
  status: string;
  incident_title: string;
  original_symptom: string;
  expected_behavior: string;
  source_fix_ref: string;
  regression_test_name: string;
  verify_command: string;
  created_at: string;
};

export default function BugMemoryPage() {
  const [demo, setDemo] = useState<DemoResponse | null>(null);
  const [selectedKey, setSelectedKey] = useState<"broken" | "fixed" | "unrelated">("broken");
  const [loading, setLoading] = useState(true);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  // Feature A: Customer report draft
  const [reportText, setReportText] = useState(
    "Quantity zero thi, lekin order export mein cell blank aaya."
  );
  const [draftResult, setDraftResult] = useState<DraftReportResponse | null>(null);
  const [drafting, setDrafting] = useState(false);

  // Feature E: Release check filter
  const [releaseFilter, setReleaseFilter] = useState<string>("all");

  // Demo 2 / Feature F: Fix & Open PR
  const [fixPrResult, setFixPrResult] = useState<DemoFixPRResponse | null>(null);
  const [fixingPr, setFixingPr] = useState(false);

  // Authenticated project memories
  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState("");
  const [memories, setMemories] = useState<SavedMemory[]>([]);
  const [incidentTitle, setIncidentTitle] = useState("");
  const [symptom, setSymptom] = useState("");
  const [expectedBehavior, setExpectedBehavior] = useState("");
  const [fixRef, setFixRef] = useState("");
  const [testName, setTestName] = useState("");
  const [savingMemory, setSavingMemory] = useState(false);

  const loadDemo = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = (await api.bugMemoryDemo()) as unknown as DemoResponse;
      setDemo(res);
      setSelectedKey(res.candidate_key);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not load Bug Memory demo."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  const loadProjectMemories = useCallback(async (projectId: string) => {
    if (!projectId) return;
    try {
      const rows = (await api.bugMemories(projectId)) as unknown as SavedMemory[];
      setMemories(rows);
    } catch {
      setMemories([]);
    }
  }, []);

  useEffect(() => {
    void loadDemo();
    if (getStoredToken()) {
      api
        .listProjects()
        .then((list) => {
          setProjects(list);
          if (list.length > 0) {
            setSelectedProjectId(list[0].id);
            void loadProjectMemories(list[0].id);
          }
        })
        .catch(() => {
          // Demo works without auth
        });
    }
  }, [loadDemo, loadProjectMemories]);

  const handleCheckCandidate = async () => {
    setChecking(true);
    setError(null);
    try {
      const res = (await api.bugMemoryDemoCheck(selectedKey)) as unknown as DemoResponse;
      setDemo(res);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Candidate check failed."
      );
    } finally {
      setChecking(false);
    }
  };

  const handleDraftReport = async (e: React.FormEvent) => {
    e.preventDefault();
    setDrafting(true);
    setError(null);
    try {
      const res = (await api.bugMemoryDemoDraftFromReport(
        reportText
      )) as unknown as DraftReportResponse;
      setDraftResult(res);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not draft test from report."
      );
    } finally {
      setDrafting(false);
    }
  };

  const handleFixAndOpenPR = async () => {
    setFixingPr(true);
    setError(null);
    try {
      const res = (await api.bugMemoryDemoFixPR()) as unknown as DemoFixPRResponse;
      setFixPrResult(res);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Fix & Open PR failed."
      );
    } finally {
      setFixingPr(false);
    }
  };

  const handleCreateMemory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedProjectId) return;
    setSavingMemory(true);
    setError(null);
    try {
      const created = (await api.createBugMemory(selectedProjectId, {
        incident_title: incidentTitle,
        original_symptom: symptom,
        expected_behavior: expectedBehavior,
        source_fix_ref: fixRef,
        regression_test_name: testName,
      })) as unknown as SavedMemory;
      setMemories((prev) => [created, ...prev]);
      setIncidentTitle("");
      setSymptom("");
      setExpectedBehavior("");
      setFixRef("");
      setTestName("");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to save bug memory."
      );
    } finally {
      setSavingMemory(false);
    }
  };

  const copyCommand = async (cmd: string) => {
    try {
      await navigator.clipboard.writeText(cmd);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore clipboard restrictions
    }
  };

  const run = demo?.check_run;
  const isRegression = run?.verdict === "regression_confirmed";
  const isPassed = run?.verdict === "passed";
  const filteredReleaseItems =
    demo?.release_check.items.filter(
      (i) => releaseFilter === "all" || i.bucket === releaseFilter
    ) ?? [];

  return (
    <AppShell
      title="Bug Memory"
      subtitle="Remember fixed bugs, replay historical failures, check related paths, and open verified fix PRs."
    >
      <div className="space-y-6">
        {error && (
          <div
            role="alert"
            className="rounded-xl border border-rose-300 bg-rose-50 p-4 text-sm text-rose-950"
          >
            {error}
          </div>
        )}

        {loading || !demo ? (
          <div className="rounded-xl border border-slate-200 bg-surface p-6 text-sm text-slate-600">
            Loading Bug Memory workspace...
          </div>
        ) : (
          <>
            {/* Demo 1 Header & Candidate Selector */}
            <section className="rounded-xl border border-slate-200 bg-surface p-5 shadow-sm space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <span className="inline-flex items-center rounded-full bg-violet-100 px-2.5 py-0.5 text-xs font-semibold text-violet-900">
                    Demo 1 · {demo.project.label}
                  </span>
                  <h2 className="mt-1 text-lg font-semibold text-slate-900">
                    {demo.project.name}
                  </h2>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    aria-label="Select candidate change"
                    value={selectedKey}
                    onChange={(e) =>
                      setSelectedKey(e.target.value as "broken" | "fixed" | "unrelated")
                    }
                    className="rounded-lg border border-slate-300 bg-canvas px-3 py-2 text-sm text-slate-900 focus:border-violet-600 focus:outline-none"
                  >
                    {demo.candidates.map((c) => (
                      <option key={c.key} value={c.key}>
                        {c.label}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    onClick={handleCheckCandidate}
                    disabled={checking}
                    className="inline-flex items-center gap-2 rounded-lg bg-violet-700 px-4 py-2 text-sm font-medium text-white hover:bg-violet-800 disabled:opacity-50"
                  >
                    <Play className="h-4 w-4" aria-hidden="true" />
                    {checking ? "Checking..." : "Check candidate change"}
                  </button>
                </div>
              </div>

              <div className="rounded-lg border border-slate-200 bg-canvas p-3 font-mono text-xs text-slate-800 whitespace-pre-wrap">
                {run?.code_excerpt}
              </div>
            </section>

            {/* Feature A: Customer Case to Test */}
            <section className="rounded-xl border border-slate-200 bg-surface p-5 space-y-4">
              <h3 className="text-sm font-semibold uppercase tracking-wider text-violet-ink">
                Feature A · Customer Case to Test
              </h3>
              <form onSubmit={handleDraftReport} className="flex flex-wrap gap-3">
                <input
                  type="text"
                  value={reportText}
                  onChange={(e) => setReportText(e.target.value)}
                  className="flex-1 min-w-[260px] rounded-lg border border-slate-300 bg-canvas px-3 py-2 text-sm text-slate-900"
                  placeholder="Describe the customer bug report..."
                />
                <button
                  type="submit"
                  disabled={drafting}
                  className="rounded-lg bg-violet-700 px-4 py-2 text-sm font-medium text-white hover:bg-violet-800 disabled:opacity-50"
                >
                  {drafting ? "Drafting..." : "Draft test from report"}
                </button>
              </form>
              {draftResult && (
                <div className="rounded-lg border border-slate-200 bg-canvas p-4 space-y-2 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-900">
                      {draftResult.incident_title}
                    </span>
                    <span className="rounded-full bg-amber-100 px-2 py-0.5 font-semibold text-amber-900 uppercase">
                      {draftResult.status}
                    </span>
                  </div>
                  <p className="text-slate-700">
                    <strong>Input:</strong>{" "}
                    <code className="font-mono">{draftResult.input_example}</code>
                  </p>
                  <p className="text-slate-700">
                    <strong>Observed:</strong> {draftResult.observed_output} ·{" "}
                    <strong>Expected:</strong> {draftResult.expected_behavior}
                  </p>
                  {draftResult.clarification_question && (
                    <div className="rounded border border-amber-300 bg-amber-50 p-2 text-amber-950">
                      <strong>Clarification needed:</strong>{" "}
                      {draftResult.clarification_question}
                    </div>
                  )}
                  <pre className="overflow-x-auto rounded border border-slate-200 bg-white p-2.5 font-mono text-[11px] text-slate-800">
                    {draftResult.generated_test_code}
                  </pre>
                </div>
              )}
            </section>

            {/* Features B, C, D: Replay, Cross-Path, PR Proof */}
            {run && (
              <div className="grid gap-5 lg:grid-cols-3">
                {/* Feature B: Missed Bug Replay */}
                <section className="rounded-xl border border-slate-200 bg-surface p-5 space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-violet-ink">
                      <History className="h-4 w-4" aria-hidden="true" />
                      1. Pehle kya hua tha (Replay)
                    </span>
                    <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-semibold text-emerald-900">
                      {demo.replay.label}
                    </span>
                  </div>
                  <h3 className="text-base font-semibold text-slate-900">
                    {demo.memory.incident_title}
                  </h3>
                  <p className="text-xs text-slate-700">
                    Entry point: <code className="font-mono">{demo.replay.entry_point}</code>
                  </p>
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <div className="rounded border border-rose-200 bg-rose-50 p-2">
                      <p className="font-semibold text-rose-900">
                        {demo.replay.bad_revision} ({demo.replay.bad_status})
                      </p>
                      <pre className="mt-1 font-mono text-[11px] text-rose-950">
                        {demo.replay.bad_actual_output}
                      </pre>
                    </div>
                    <div className="rounded border border-emerald-200 bg-emerald-50 p-2">
                      <p className="font-semibold text-emerald-900">
                        {demo.replay.fixed_revision} ({demo.replay.fixed_status})
                      </p>
                      <pre className="mt-1 font-mono text-[11px] text-emerald-950">
                        {demo.replay.fixed_actual_output}
                      </pre>
                    </div>
                  </div>
                </section>

                {/* Feature C: Same Bug, Different Place */}
                <section className="rounded-xl border border-slate-200 bg-surface p-5 space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold uppercase tracking-wider text-violet-ink">
                      2. Is change mein kya hua
                    </span>
                    <span
                      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                        isRegression
                          ? "bg-rose-100 text-rose-900"
                          : isPassed
                          ? "bg-emerald-100 text-emerald-900"
                          : "bg-amber-100 text-amber-900"
                      }`}
                    >
                      {isRegression ? (
                        <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                      ) : (
                        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                      )}
                      {isRegression ? "Regression confirmed" : "Passed"}
                    </span>
                  </div>

                  <div className="space-y-2">
                    {demo.cross_path.paths.map((p) => (
                      <div
                        key={p.path_id}
                        className="rounded-lg border border-slate-200 bg-canvas p-2.5 text-xs space-y-1"
                      >
                        <div className="flex items-center justify-between font-semibold text-slate-900">
                          <span>{p.name}</span>
                          <span
                            className={
                              p.verdict === "passed"
                                ? "text-emerald-700"
                                : "text-rose-700"
                            }
                          >
                            {p.verdict}
                          </span>
                        </div>
                        <p className="font-mono text-[11px] text-slate-600">
                          {p.entry_point}
                        </p>
                        <p className="text-slate-600">{p.suggestion_reason}</p>
                        <p className="text-slate-800">{p.headline}</p>
                      </div>
                    ))}
                  </div>

                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-2">
                      <p className="font-semibold text-emerald-900">Expected</p>
                      <p className="font-mono text-emerald-950">{run.expected_cell}</p>
                    </div>
                    <div
                      className={`rounded-lg border p-2 ${
                        isRegression
                          ? "border-rose-200 bg-rose-50"
                          : "border-emerald-200 bg-emerald-50"
                      }`}
                    >
                      <p className="font-semibold text-slate-900">Actual</p>
                      <p className="font-mono text-slate-950">{run.actual_cell}</p>
                    </div>
                  </div>
                </section>

                {/* Feature D: PR Proof & Repro Command */}
                <section className="rounded-xl border border-slate-200 bg-surface p-5 space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-violet-ink">
                      <Terminal className="h-4 w-4" aria-hidden="true" />
                      3. PR Proof & Verify
                    </span>
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                      {demo.pr_preview.mode}
                    </span>
                  </div>
                  <p className="text-xs text-slate-700">
                    <strong>Incident:</strong> {demo.pr_preview.relevant_incident}
                  </p>
                  <p className="text-xs text-slate-700">
                    <strong>Path:</strong>{" "}
                    <code className="font-mono">{demo.pr_preview.path_tested}</code> (head{" "}
                    <code className="font-mono">{demo.pr_preview.head_sha}</code>)
                  </p>
                  <div className="rounded-lg border border-slate-200 bg-canvas p-2.5 font-mono text-[11px] text-slate-900 break-all">
                    {demo.pr_preview.reproduce_command}
                  </div>
                  <button
                    type="button"
                    onClick={() => void copyCommand(demo.pr_preview.reproduce_command)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-canvas px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-100"
                  >
                    <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                    {copied ? "Copied" : "Copy command"}
                  </button>
                </section>
              </div>
            )}

            {/* Feature E: Pre-release Incident Check */}
            <section className="rounded-xl border border-slate-200 bg-surface p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="inline-flex items-center gap-1.5 text-sm font-semibold uppercase tracking-wider text-violet-ink">
                    <ShieldCheck className="h-4 w-4" aria-hidden="true" />
                    Feature E · Release Incident Check
                  </h3>
                  <p className="text-xs text-slate-600">
                    Bound to RC <code className="font-mono">{demo.release_check.release_candidate_sha}</code> vs base{" "}
                    <code className="font-mono">{demo.release_check.base_revision}</code>
                  </p>
                </div>
                <div className="flex flex-wrap gap-2 text-xs">
                  {(["all", "passed", "failed", "skipped", "unable_to_run"] as const).map(
                    (bucket) => {
                      const count =
                        bucket === "all"
                          ? demo.release_check.items.length
                          : demo.release_check.counts[bucket];
                      return (
                        <button
                          key={bucket}
                          type="button"
                          onClick={() => setReleaseFilter(bucket)}
                          className={`rounded-lg border px-2.5 py-1 font-medium capitalize ${
                            releaseFilter === bucket
                              ? "border-violet-600 bg-violet-50 text-violet-900"
                              : "border-slate-200 bg-canvas text-slate-700"
                          }`}
                        >
                          {bucket.replace("_", " ")}: {count}
                        </button>
                      );
                    }
                  )}
                </div>
              </div>
              <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-canvas">
                {filteredReleaseItems.map((item) => (
                  <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 p-3 text-xs">
                    <div>
                      <p className="font-semibold text-slate-900">{item.path_name}</p>
                      <p className="font-mono text-[11px] text-slate-600">
                        {item.entry_point} — {item.headline}
                      </p>
                    </div>
                    <span
                      className={`rounded-full px-2.5 py-0.5 font-semibold ${
                        item.bucket === "passed"
                          ? "bg-emerald-100 text-emerald-900"
                          : "bg-rose-100 text-rose-900"
                      }`}
                    >
                      {item.verdict}
                    </span>
                  </li>
                ))}
              </ul>
            </section>

            {/* Demo 2 / Feature F: Fix & Open PR (Mutable Default List) */}
            <section className="rounded-xl border border-violet-200 bg-surface p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <span className="inline-flex items-center rounded-full bg-violet-100 px-2.5 py-0.5 text-xs font-semibold text-violet-900">
                    Demo 2 · Feature F
                  </span>
                  <h3 className="mt-1 text-base font-semibold text-slate-900">
                    Mutable Default List (<code className="font-mono">collect.py</code>) — Fix &amp; Open PR
                  </h3>
                  <p className="text-xs text-slate-600">
                    Two independent calls <code className="font-mono">collect(&apos;a&apos;)</code> and{" "}
                    <code className="font-mono">collect(&apos;b&apos;)</code> share the same default list.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={handleFixAndOpenPR}
                  disabled={fixingPr}
                  className="inline-flex items-center gap-2 rounded-lg bg-violet-700 px-4 py-2 text-sm font-medium text-white hover:bg-violet-800 disabled:opacity-50"
                >
                  <Wrench className="h-4 w-4" aria-hidden="true" />
                  {fixingPr ? "Verifying & committing..." : "Fix & Open PR"}
                </button>
              </div>

              {fixPrResult && (
                <div className="rounded-lg border border-slate-200 bg-canvas p-4 space-y-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 font-mono font-semibold text-slate-900">
                      <GitBranch className="h-3.5 w-3.5 text-violet-ink" aria-hidden="true" />
                      {fixPrResult.branch_name} @ {fixPrResult.commit_sha.slice(0, 10)}
                    </span>
                    <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 font-semibold text-amber-900">
                      <GitPullRequest className="h-3.5 w-3.5" aria-hidden="true" />
                      {fixPrResult.mode}
                    </span>
                  </div>
                  <div className="grid gap-2 md:grid-cols-2">
                    <div className="rounded border border-rose-200 bg-rose-50 p-2.5">
                      <p className="font-semibold text-rose-900">Before (failing assertion)</p>
                      <p className="mt-1 font-mono text-rose-950">{fixPrResult.before_evidence}</p>
                    </div>
                    <div className="rounded border border-emerald-200 bg-emerald-50 p-2.5">
                      <p className="font-semibold text-emerald-900">
                        After (syntax {fixPrResult.syntax_valid ? "valid" : "invalid"}, tests{" "}
                        {fixPrResult.tests_passed ? "passed" : "failed"})
                      </p>
                      <p className="mt-1 font-mono text-emerald-950">{fixPrResult.after_evidence}</p>
                    </div>
                  </div>
                  <pre className="overflow-x-auto rounded border border-slate-200 bg-white p-2.5 font-mono text-[11px] text-slate-800">
                    {fixPrResult.diff_text}
                  </pre>
                  <p className="font-mono text-[11px] text-slate-600">
                    Reproduce: {fixPrResult.reproduction_command}
                  </p>
                </div>
              )}
            </section>

            {/* Authenticated Project Bug Memories */}
            {projects.length > 0 && (
              <section className="rounded-xl border border-slate-200 bg-surface p-5 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <h2 className="text-base font-semibold text-slate-900">
                    Saved Project Bug Memories
                  </h2>
                  <select
                    aria-label="Select project"
                    value={selectedProjectId}
                    onChange={(e) => {
                      setSelectedProjectId(e.target.value);
                      void loadProjectMemories(e.target.value);
                    }}
                    className="rounded-lg border border-slate-300 bg-canvas px-3 py-1.5 text-sm text-slate-900"
                  >
                    {projects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </div>

                <form onSubmit={handleCreateMemory} className="grid gap-3 md:grid-cols-2">
                  <input
                    type="text"
                    required
                    value={incidentTitle}
                    onChange={(e) => setIncidentTitle(e.target.value)}
                    placeholder="Incident title"
                    className="rounded-lg border border-slate-300 bg-canvas px-3 py-2 text-sm"
                  />
                  <input
                    type="text"
                    required
                    value={testName}
                    onChange={(e) => setTestName(e.target.value)}
                    placeholder="Linked test name"
                    className="rounded-lg border border-slate-300 bg-canvas px-3 py-2 text-sm"
                  />
                  <input
                    type="text"
                    required
                    value={symptom}
                    onChange={(e) => setSymptom(e.target.value)}
                    placeholder="Original symptom"
                    className="rounded-lg border border-slate-300 bg-canvas px-3 py-2 text-sm"
                  />
                  <input
                    type="text"
                    required
                    value={expectedBehavior}
                    onChange={(e) => setExpectedBehavior(e.target.value)}
                    placeholder="Expected behavior"
                    className="rounded-lg border border-slate-300 bg-canvas px-3 py-2 text-sm"
                  />
                  <input
                    type="text"
                    value={fixRef}
                    onChange={(e) => setFixRef(e.target.value)}
                    placeholder="Source fix reference (optional)"
                    className="rounded-lg border border-slate-300 bg-canvas px-3 py-2 text-sm"
                  />
                  <button
                    type="submit"
                    disabled={savingMemory}
                    className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-violet-700 px-4 py-2 text-sm font-medium text-white hover:bg-violet-800 disabled:opacity-50"
                  >
                    <Plus className="h-4 w-4" aria-hidden="true" />
                    {savingMemory ? "Saving..." : "Save bug memory"}
                  </button>
                </form>

                {memories.length === 0 ? (
                  <p className="text-xs text-slate-600">
                    No bug memories saved for this project yet.
                  </p>
                ) : (
                  <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-canvas">
                    {memories.map((m) => (
                      <li key={m.id} className="p-3 text-sm space-y-1">
                        <div className="flex items-center justify-between">
                          <p className="font-semibold text-slate-900">{m.incident_title}</p>
                          <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] uppercase text-slate-700">
                            {m.status}
                          </span>
                        </div>
                        <p className="text-xs text-slate-700">{m.expected_behavior}</p>
                        <p className="font-mono text-[11px] text-slate-500">
                          Test: {m.regression_test_name}
                          {m.source_fix_ref ? ` · Fix: ${m.source_fix_ref}` : ""}
                        </p>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            )}
          </>
        )}
      </div>
    </AppShell>
  );
}
