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
} from "@/types/bugdna";
import { Bot, Check, FlaskConical, RotateCcw, Wrench, X } from "lucide-react";

export default function FindingDetailsPage({
  params,
}: {
  params: Promise<{ scanId: string; findingId: string }>;
}) {
  const { scanId, findingId } = use(params);
  const [finding, setFinding] = useState<Finding | null>(null);
  const [explanation, setExplanation] = useState<RootCauseExplanation | null>(null);
  const [aiStatus, setAiStatus] = useState<string | null>(null);
  const [aiHypothesis, setAiHypothesis] = useState<Record<string, string> | null>(null);
  const [fix, setFix] = useState<FixProposal | null>(null);
  const [testProp, setTestProp] = useState<RegressionTestProposal | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .getScanReport(scanId)
      .then((report) => {
        for (const file of report.files) {
          const found = file.findings.find((f) => f.occurrence_id === findingId);
          if (found) {
            setFinding(found);
            break;
          }
        }
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load"));

    api
      .explainFinding(scanId, findingId)
      .then(setExplanation)
      .catch(() => {});
  }, [scanId, findingId]);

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
          ? `${finding.path}:${finding.line}-${finding.end_line}`
          : "Loading finding evidence..."
      }
    >
      {error && (
        <div className="mb-4 rounded-lg border border-[#EF4444]/40 bg-[#EF4444]/10 p-3 text-sm text-[#EF4444]">
          {error}
        </div>
      )}

      {finding && (
        <div className="space-y-6">
          <div className="rounded-xl border border-slate-800 bg-[#121A2B] p-5 space-y-3">
            <div className="flex flex-wrap items-center gap-3">
              <SeverityBadge severity={finding.severity} />
              <span className="rounded-full border border-slate-700 px-2.5 py-0.5 text-xs text-slate-300">
                Confidence: {finding.confidence}
              </span>
              <span className="rounded-full border border-slate-700 px-2.5 py-0.5 text-xs text-slate-300">
                Lifecycle: {finding.lifecycle} ({finding.historical_occurrences})
              </span>
            </div>
            <p className="text-sm text-slate-200">{finding.description}</p>
            <div className="rounded-lg bg-[#0B1020] p-3 font-mono text-xs text-slate-300">
              <p>Fingerprint: {finding.exact_fingerprint}</p>
              <p className="mt-1">Similarity Group: {finding.similarity_group}</p>
              <p className="mt-1 text-[#22D3EE]">Evidence: {finding.evidence}</p>
            </div>
          </div>

          {explanation && (
            <div className="rounded-xl border border-slate-800 bg-[#121A2B] p-5 space-y-3">
              <h2 className="text-sm font-semibold text-[#22D3EE]">
                Root Cause Analysis (Evidence-Based)
              </h2>
              <p className="text-sm text-slate-200">{explanation.what_happened}</p>
              <p className="text-sm text-slate-300">{explanation.why_it_happens}</p>
              <p className="text-sm text-slate-400">
                <strong className="text-slate-200">Impact:</strong>{" "}
                {explanation.potential_impact}
              </p>
              <p className="text-sm text-[#22C55E]">
                <strong>Remediation:</strong> {explanation.how_to_fix}
              </p>
            </div>
          )}

          <div className="grid gap-6 lg:grid-cols-2">
            <div className="rounded-xl border border-slate-800 bg-[#121A2B] p-5 space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-sm font-semibold">
                  <Wrench className="h-4 w-4 text-[#7C5CFC]" />
                  Safe Fix Generator
                </h2>
                <button
                  onClick={handleGenerateFix}
                  className="rounded-lg bg-[#7C5CFC] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#6D4AF5]"
                >
                  Generate Fix
                </button>
              </div>
              {fix && (
                <div className="space-y-3">
                  <p className="text-xs text-slate-400">
                    Status: <span className="text-white">{fix.status}</span> · Method:{" "}
                    {fix.generation_method}
                  </p>
                  <p className="text-sm text-slate-200">{fix.explanation}</p>
                  {fix.unified_diff && (
                    <pre className="max-h-60 overflow-auto rounded-lg bg-[#0B1020] p-3 font-mono text-xs text-slate-200">
                      {fix.unified_diff}
                    </pre>
                  )}
                  <div className="flex flex-wrap gap-2">
                    {fix.status === "proposed" && fix.applicable && (
                      <>
                        <button
                          onClick={async () =>
                            setFix(await api.approveFix(fix.fix_id, fix.diff_hash))
                          }
                          className="inline-flex items-center gap-1 rounded-lg bg-[#22C55E]/20 px-3 py-1.5 text-xs font-medium text-[#22C55E]"
                        >
                          <Check className="h-3.5 w-3.5" /> Approve
                        </button>
                        <button
                          onClick={async () => setFix(await api.rejectFix(fix.fix_id))}
                          className="inline-flex items-center gap-1 rounded-lg bg-[#EF4444]/20 px-3 py-1.5 text-xs font-medium text-[#EF4444]"
                        >
                          <X className="h-3.5 w-3.5" /> Reject
                        </button>
                      </>
                    )}
                    {fix.status === "approved" && (
                      <button
                        onClick={async () => setFix(await api.applyFix(fix.fix_id))}
                        className="rounded-lg bg-[#7C5CFC] px-3 py-1.5 text-xs font-medium text-white"
                      >
                        Apply Approved Patch
                      </button>
                    )}
                    {fix.status === "applied" && (
                      <button
                        onClick={async () => setFix(await api.rollbackFix(fix.fix_id))}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-200"
                      >
                        <RotateCcw className="h-3.5 w-3.5" /> Rollback
                      </button>
                    )}
                  </div>
                </div>
              )}
            </div>

            <div className="rounded-xl border border-slate-800 bg-[#121A2B] p-5 space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-2 text-sm font-semibold">
                  <FlaskConical className="h-4 w-4 text-[#22D3EE]" />
                  Regression Test Generator
                </h2>
                <button
                  onClick={handleGenerateTest}
                  className="rounded-lg bg-[#22D3EE]/20 px-3 py-1.5 text-xs font-medium text-[#22D3EE]"
                >
                  Generate Test
                </button>
              </div>
              {testProp && (
                <div className="space-y-3">
                  <p className="text-xs text-slate-400">
                    {testProp.test_filename} · Status:{" "}
                    <span className="text-white">{testProp.status}</span>
                  </p>
                  <pre className="max-h-52 overflow-auto rounded-lg bg-[#0B1020] p-3 font-mono text-xs text-slate-200">
                    {testProp.test_code}
                  </pre>
                  <div className="flex gap-2">
                    {testProp.status === "proposed" && (
                      <button
                        onClick={async () =>
                          setTestProp(await api.approveTest(testProp.test_id))
                        }
                        className="rounded-lg bg-[#22C55E]/20 px-3 py-1.5 text-xs font-medium text-[#22C55E]"
                      >
                        Approve Test
                      </button>
                    )}
                    {testProp.status === "approved" && (
                      <button
                        onClick={async () =>
                          setTestProp(await api.executeTest(testProp.test_id))
                        }
                        className="rounded-lg bg-[#7C5CFC] px-3 py-1.5 text-xs font-medium text-white"
                      >
                        Run in Isolated Runner
                      </button>
                    )}
                  </div>
                  {testProp.execution_result && (
                    <p className="text-xs text-slate-300">
                      Runner output: {testProp.execution_result.output}
                    </p>
                  )}
                </div>
              )}
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-[#121A2B] p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="flex items-center gap-2 text-sm font-semibold">
                <Bot className="h-4 w-4 text-[#7C5CFC]" />
                Optional AI Debugging Assistant
              </h2>
              <button
                onClick={askAI}
                className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-200 hover:border-slate-500"
              >
                Request AI Hypothesis
              </button>
            </div>
            {aiStatus && (
              <p className="text-xs text-slate-400">
                AI Status: <span className="text-white">{aiStatus}</span>
                {aiStatus !== "generated" &&
                  " (Core deterministic debugging remains fully functional offline.)"}
              </p>
            )}
            {aiHypothesis && (
              <pre className="overflow-auto rounded-lg bg-[#0B1020] p-3 text-xs text-slate-200">
                {JSON.stringify(aiHypothesis, null, 2)}
              </pre>
            )}
          </div>
        </div>
      )}
    </AppShell>
  );
}
