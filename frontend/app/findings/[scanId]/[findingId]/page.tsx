"use client";

import { use, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { SeverityBadge } from "@/components/SeverityBadge";
import { api } from "@/lib/api";
import type {
  Finding,
  FixProposal,
  RegressionTestProposal,
  RootCauseExplanation,
  SavedFinding,
} from "@/types/bugdna";
import {
  Bot,
  Check,
  Copy,
  Dna,
  FlaskConical,
  RotateCcw,
  Wrench,
  X,
} from "lucide-react";

type DisplayFinding = (Finding | SavedFinding) & {
  end_line?: number;
  confidence?: string;
  description?: string;
  historical_occurrences?: number;
  lifecycle?: string;
  similarity_group?: string;
};

export default function FindingDetailsPage({
  params,
}: {
  params: Promise<{ scanId: string; findingId: string }>;
}) {
  const { scanId, findingId } = use(params);
  const [finding, setFinding] = useState<DisplayFinding | null>(null);
  const [explanation, setExplanation] = useState<RootCauseExplanation | null>(null);
  const [aiStatus, setAiStatus] = useState<string | null>(null);
  const [aiHypothesis, setAiHypothesis] = useState<Record<string, string> | null>(null);
  const [fix, setFix] = useState<FixProposal | null>(null);
  const [testProp, setTestProp] = useState<RegressionTestProposal | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    let active = true;
    api
      .getScanReport(scanId)
      .then((report) => {
        for (const file of report.files) {
          const found = file.findings.find((f) => f.occurrence_id === findingId);
          if (found && active) {
            setFinding(found);
            return;
          }
        }
        return api.getSavedFinding(findingId).then((sf) => {
          if (active) setFinding(sf);
        });
      })
      .catch(() =>
        api
          .getSavedFinding(findingId)
          .then((sf) => {
            if (active) setFinding(sf);
          })
          .catch((err) => {
            if (active) setError(err instanceof Error ? err.message : "Failed to load finding");
          })
      );

    api
      .explainFinding(scanId, findingId)
      .then((ex) => {
        if (active) setExplanation(ex);
      })
      .catch(() =>
        api
          .explainSavedFinding(findingId)
          .then((ex) => {
            if (active) setExplanation(ex);
          })
          .catch(() => {})
      );

    return () => {
      active = false;
    };
  }, [scanId, findingId]);

  const copyFingerprint = async () => {
    if (!finding?.exact_fingerprint) return;
    try {
      await navigator.clipboard.writeText(finding.exact_fingerprint);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // ignore clipboard errors
    }
  };

  const askAI = async () => {
    setError(null);
    try {
      const res = await api.assistFinding(
        scanId,
        findingId,
        "Explain the trigger and suggest a safe verification step."
      );
      setAiStatus(res.status);
      setAiHypothesis(res.hypothesis);
    } catch (err) {
      setError(err instanceof Error ? err.message : "AI assist failed");
    }
  };

  const handleGenerateFix = async () => {
    setError(null);
    try {
      setFix(await api.generateFix(scanId, findingId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Fix generation failed");
    }
  };

  const handleGenerateTest = async () => {
    setError(null);
    try {
      setTestProp(await api.generateTest(scanId, findingId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Test generation failed");
    }
  };

  return (
    <AppShell
      title={finding ? `${finding.rule_id} · ${finding.title}` : "Finding Details"}
      subtitle={
        finding
          ? `${finding.path}:${finding.line}-${finding.end_line ?? finding.line}`
          : "Loading finding evidence..."
      }
    >
      {error && (
        <div
          role="alert"
          className="mb-4 rounded-lg border border-[#EF4444]/40 bg-[#EF4444]/10 p-3 text-sm text-red-800"
        >
          {error}
        </div>
      )}

      {finding && (
        <div className="space-y-6">
          {/* BugDNA Fingerprint & Evidence Card */}
          <section className="rounded-xl border border-slate-200 bg-surface p-5 space-y-4">
            <div className="flex flex-wrap items-center gap-3">
              <SeverityBadge severity={finding.severity} />
              {finding.confidence && (
                <span className="rounded-full border border-slate-300 px-2.5 py-0.5 text-xs text-slate-700">
                  Confidence: {finding.confidence}
                </span>
              )}
              {finding.lifecycle && (
                <span className="rounded-full border border-slate-300 px-2.5 py-0.5 text-xs capitalize text-slate-700">
                  {finding.lifecycle} ({finding.historical_occurrences ?? 1}x)
                </span>
              )}
            </div>
            {finding.description && (
              <p className="text-sm text-slate-800">{finding.description}</p>
            )}

            {/* BugDNA Fingerprint Identity */}
            <div className="rounded-lg border border-[#7C5CFC]/30 bg-canvas p-4 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-xs font-semibold text-cyan-800">
                  <Dna className="h-4 w-4 text-violet-ink" aria-hidden="true" />
                  <span>BugDNA Fingerprint</span>
                </div>
                <button
                  type="button"
                  onClick={copyFingerprint}
                  className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-surface px-2.5 py-1 text-xs text-slate-800 hover:border-[#22D3EE]"
                >
                  {copied ? (
                    <>
                      <Check className="h-3.5 w-3.5 text-emerald-800" aria-hidden="true" />
                      Copied
                    </>
                  ) : (
                    <>
                      <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                      Copy full fingerprint
                    </>
                  )}
                </button>
              </div>
              <p className="font-mono text-xs text-slate-800" title={finding.exact_fingerprint}>
                {finding.exact_fingerprint.slice(0, 16)}…
              </p>
              {finding.similarity_group && (
                <p className="font-mono text-xs text-slate-600">
                  Similarity group: {finding.similarity_group}
                </p>
              )}
              <div className="overflow-x-auto border-t border-slate-200 pt-2">
                <pre className="font-mono text-xs text-cyan-800">{finding.evidence}</pre>
              </div>
            </div>
          </section>

          {explanation && (
            <section className="rounded-xl border border-slate-200 bg-surface p-5 space-y-3">
              <h2 className="text-sm font-semibold text-cyan-800">
                Root Cause Analysis (Evidence-Based)
              </h2>
              <p className="text-sm text-slate-800">{explanation.what_happened}</p>
              <p className="text-sm text-slate-700">{explanation.why_it_happens}</p>
              <p className="text-sm text-slate-600">
                <strong className="text-slate-800">Impact:</strong>{" "}
                {explanation.potential_impact}
              </p>
              <p className="text-sm text-emerald-800">
                <strong>Remediation:</strong> {explanation.how_to_fix}
              </p>
            </section>
          )}

          <div className="grid gap-6 lg:grid-cols-2">
            <section className="min-w-0 rounded-xl border border-slate-200 bg-surface p-5 space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-sm font-semibold">
                  <Wrench className="h-4 w-4 text-violet-ink" aria-hidden="true" />
                  Safe Fix Generator
                </h2>
                <button
                  type="button"
                  onClick={handleGenerateFix}
                  className="rounded-lg bg-violet-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-violet-800"
                >
                  Generate Fix
                </button>
              </div>
              {fix && (
                <div className="space-y-3">
                  <p className="text-xs text-slate-600">
                    Status: <span className="text-slate-900">{fix.status}</span> · Method:{" "}
                    {fix.generation_method}
                  </p>
                  <p className="text-sm text-slate-800">{fix.explanation}</p>
                  {fix.unified_diff && (
                    <pre className="max-h-60 max-w-full overflow-x-auto overflow-y-auto rounded-lg bg-canvas p-3 font-mono text-xs text-slate-800">
                      {fix.unified_diff}
                    </pre>
                  )}
                  <div className="flex flex-wrap gap-2">
                    {fix.status === "proposed" && fix.applicable && (
                      <>
                        <button
                          type="button"
                          onClick={async () =>
                            setFix(await api.approveFix(fix.fix_id, fix.diff_hash))
                          }
                          className="inline-flex items-center gap-1 rounded-lg bg-[#22C55E]/20 px-3 py-1.5 text-xs font-medium text-emerald-800"
                        >
                          <Check className="h-3.5 w-3.5" aria-hidden="true" /> Approve
                        </button>
                        <button
                          type="button"
                          onClick={async () => setFix(await api.rejectFix(fix.fix_id))}
                          className="inline-flex items-center gap-1 rounded-lg bg-[#EF4444]/20 px-3 py-1.5 text-xs font-medium text-red-800"
                        >
                          <X className="h-3.5 w-3.5" aria-hidden="true" /> Reject
                        </button>
                      </>
                    )}
                    {fix.status === "approved" && (
                      <button
                        type="button"
                        onClick={async () => setFix(await api.applyFix(fix.fix_id))}
                        className="rounded-lg bg-violet-700 px-3 py-1.5 text-xs font-medium text-white"
                      >
                        Apply Approved Patch
                      </button>
                    )}
                    {fix.status === "applied" && (
                      <button
                        type="button"
                        onClick={async () => setFix(await api.rollbackFix(fix.fix_id))}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs text-slate-800"
                      >
                        <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" /> Rollback
                      </button>
                    )}
                  </div>
                </div>
              )}
            </section>

            <section className="min-w-0 rounded-xl border border-slate-200 bg-surface p-5 space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-sm font-semibold">
                  <FlaskConical className="h-4 w-4 text-cyan-800" aria-hidden="true" />
                  Regression Test Generator
                </h2>
                <button
                  type="button"
                  onClick={handleGenerateTest}
                  className="rounded-lg bg-[#22D3EE]/20 px-3 py-1.5 text-xs font-medium text-cyan-800"
                >
                  Generate Test
                </button>
              </div>
              {testProp && (
                <div className="space-y-3">
                  <p className="text-xs text-slate-600">
                    <span className="font-mono">{testProp.test_filename}</span> · Status:{" "}
                    <span className="text-slate-900">{testProp.status}</span>
                  </p>
                  <pre className="max-h-52 max-w-full overflow-x-auto overflow-y-auto rounded-lg bg-canvas p-3 font-mono text-xs text-slate-800">
                    {testProp.test_code}
                  </pre>
                  <div className="flex gap-2">
                    {testProp.status === "proposed" && (
                      <button
                        type="button"
                        onClick={async () =>
                          setTestProp(await api.approveTest(testProp.test_id))
                        }
                        className="rounded-lg bg-[#22C55E]/20 px-3 py-1.5 text-xs font-medium text-emerald-800"
                      >
                        Approve Test
                      </button>
                    )}
                    {testProp.status === "approved" && (
                      <button
                        type="button"
                        onClick={async () =>
                          setTestProp(await api.executeTest(testProp.test_id))
                        }
                        className="rounded-lg bg-violet-700 px-3 py-1.5 text-xs font-medium text-white"
                      >
                        Run in Isolated Runner
                      </button>
                    )}
                  </div>
                  {testProp.execution_result && (
                    <p className="text-xs text-slate-700">
                      Runner output: {testProp.execution_result.output}
                    </p>
                  )}
                </div>
              )}
            </section>
          </div>

          <section className="rounded-xl border border-slate-200 bg-surface p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="flex items-center gap-2 text-sm font-semibold">
                <Bot className="h-4 w-4 text-violet-ink" aria-hidden="true" />
                Optional AI Debugging Assistant
              </h2>
              <button
                type="button"
                onClick={askAI}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs text-slate-800 hover:border-slate-500"
              >
                Request AI Hypothesis
              </button>
            </div>
            {aiStatus && (
              <p className="text-xs text-slate-600">
                AI Status: <span className="text-slate-900">{aiStatus}</span>
                {aiStatus !== "generated" &&
                  " (Core deterministic debugging remains fully functional offline.)"}
              </p>
            )}
            {aiHypothesis && (
              <pre className="max-w-full overflow-x-auto rounded-lg bg-canvas p-3 font-mono text-xs text-slate-800">
                {JSON.stringify(aiHypothesis, null, 2)}
              </pre>
            )}
          </section>
        </div>
      )}
    </AppShell>
  );
}
