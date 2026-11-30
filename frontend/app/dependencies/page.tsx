"use client";

import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { api } from "@/lib/api";
import type { DependencyGraphReport } from "@/types/bugdna";
import { AlertTriangle, Network } from "lucide-react";

function DependenciesContent() {
  const params = useSearchParams();
  const [scanId, setScanId] = useState(params.get("scanId") ?? "");
  const [targetFile, setTargetFile] = useState("");
  const [graph, setGraph] = useState<DependencyGraphReport | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadGraph = async (id: string, target?: string) => {
    if (!id.trim()) return;
    setError(null);
    try {
      setGraph(await api.getDependencies(id.trim(), target?.trim() || undefined));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dependencies");
    }
  };

  useEffect(() => {
    const initial = params.get("scanId");
    if (initial) loadGraph(initial);
  }, [params]);

  return (
    <div className="space-y-6">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          loadGraph(scanId, targetFile);
        }}
        className="flex flex-col gap-3 rounded-xl border border-slate-800 bg-[#121A2B] p-5 sm:flex-row"
      >
        <input
          required
          value={scanId}
          onChange={(e) => setScanId(e.target.value)}
          placeholder="Scan UUID"
          className="flex-1 rounded-lg border border-slate-700 bg-[#0B1020] px-3 py-2 font-mono text-sm"
        />
        <input
          value={targetFile}
          onChange={(e) => setTargetFile(e.target.value)}
          placeholder="Optional target file for impact (e.g. pkg/core.py)"
          className="flex-1 rounded-lg border border-slate-700 bg-[#0B1020] px-3 py-2 font-mono text-sm"
        />
        <button className="inline-flex items-center justify-center gap-2 rounded-lg bg-[#7C5CFC] px-4 py-2 text-sm font-medium text-white">
          <Network className="h-4 w-4" /> Analyze Graph
        </button>
      </form>

      {error && (
        <div className="rounded-lg border border-[#EF4444]/40 bg-[#EF4444]/10 p-3 text-sm text-[#EF4444]">
          {error}
        </div>
      )}

      {graph && (
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="rounded-xl border border-slate-800 bg-[#121A2B] p-5 space-y-3">
            <h2 className="text-sm font-semibold">
              Modules ({graph.internal_modules.length} internal,{" "}
              {graph.external_dependencies.length} external)
            </h2>
            <p className="text-xs text-slate-400">
              Nodes: {graph.nodes.length} · Edges: {graph.edges.length}
            </p>
            {graph.circular_dependencies.length > 0 && (
              <div className="rounded-lg border border-[#F59E0B]/40 bg-[#F59E0B]/10 p-3 text-xs text-[#F59E0B]">
                <p className="flex items-center gap-1.5 font-semibold">
                  <AlertTriangle className="h-4 w-4" /> Circular Dependencies Detected
                </p>
                <ul className="mt-1 list-disc pl-5">
                  {graph.circular_dependencies.map((c, idx) => (
                    <li key={idx}>{c.join(" -> ")}</li>
                  ))}
                </ul>
              </div>
            )}
            <div className="max-h-64 overflow-auto space-y-1 font-mono text-xs text-slate-300">
              {graph.edges.map((e, i) => (
                <div key={i} className="rounded bg-[#0B1020] px-2.5 py-1.5">
                  [{e.kind} · {e.confidence}] {e.source} → {e.target}
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-[#121A2B] p-5 space-y-3">
            <h2 className="text-sm font-semibold">Change Impact & Limitations</h2>
            {graph.impact ? (
              <div className="space-y-2 text-xs">
                <p className="text-slate-300">
                  Target: <span className="font-mono text-[#22D3EE]">{graph.impact.target_file}</span>
                </p>
                <p className="text-slate-300">
                  Direct dependents: {graph.impact.directly_impacted_files.join(", ") || "None"}
                </p>
                <p className="text-slate-300">
                  Transitive dependents: {graph.impact.transitively_impacted_files.join(", ") || "None"}
                </p>
              </div>
            ) : (
              <p className="text-xs text-slate-400">
                Enter a target file path above to compute downstream regression zones.
              </p>
            )}
            <div className="border-t border-slate-800 pt-3">
              <p className="mb-1 text-xs font-semibold text-slate-300">Static Analysis Limitations</p>
              <ul className="list-disc space-y-1 pl-4 text-xs text-slate-400">
                {graph.limitations.map((l, i) => (
                  <li key={i}>{l}</li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default function DependenciesPage() {
  return (
    <AppShell
      title="Dependency & Impact Intelligence"
      subtitle="Inspect static import graphs, circular dependencies, and downstream regression zones"
    >
      <Suspense fallback={<p className="text-sm text-slate-400">Loading...</p>}>
        <DependenciesContent />
      </Suspense>
    </AppShell>
  );
}
