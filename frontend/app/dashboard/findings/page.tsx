"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { SeverityBadge } from "@/components/SeverityBadge";
import { api } from "@/lib/api";
import type { DashboardFindingsPage } from "@/types/bugdna";
import { ArrowLeft, ArrowRight } from "lucide-react";

function DashboardFindingsContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const severity = searchParams.get("severity") ?? "";
  const projectId = searchParams.get("project_id") ?? "";
  const offset = Number(searchParams.get("offset") ?? "0") || 0;
  const limit = 25;

  const [page, setPage] = useState<DashboardFindingsPage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    api
      .dashboardFindings({
        severity: severity || undefined,
        project_id: projectId || undefined,
        limit,
        offset,
      })
      .then((res) => {
        if (active) setPage(res);
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load findings");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [severity, projectId, offset]);

  const setOffsetParam = (nextOffset: number) => {
    const q = new URLSearchParams(searchParams.toString());
    if (nextOffset <= 0) q.delete("offset");
    else q.set("offset", String(nextOffset));
    const qs = q.toString();
    router.push(qs ? `/dashboard/findings?${qs}` : "/dashboard/findings");
  };

  const scopeTitle =
    severity === "critical,high"
      ? "Critical & High Open Findings"
      : severity
      ? `${severity} Open Findings`
      : "All Open Findings";

  return (
    <AppShell
      title={scopeTitle}
      subtitle="Deduplicated open BugDNA fingerprints across your owned projects"
      headerActions={
        <Link
          href="/dashboard"
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-surface px-3.5 py-2 text-sm text-slate-800 hover:border-slate-500"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to dashboard
        </Link>
      }
    >
      {error && (
        <div
          role="alert"
          className="mb-4 rounded-xl border border-[#EF4444]/40 bg-[#EF4444]/10 p-4 text-sm text-red-800"
        >
          {error}
        </div>
      )}

      {loading && <p className="text-sm text-slate-600">Loading findings…</p>}

      {!loading && page && (
        <section className="rounded-xl border border-slate-200 bg-surface p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-slate-700">
              Showing{" "}
              <span className="font-semibold text-slate-900 tabular-nums">
                {page.total === 0 ? 0 : page.offset + 1}–
                {Math.min(page.offset + page.items.length, page.total)}
              </span>{" "}
              of{" "}
              <span className="font-semibold text-slate-900 tabular-nums">
                {page.total}
              </span>{" "}
              deduplicated open findings
            </p>
            <div className="flex gap-2 text-xs">
              <Link
                href="/dashboard/findings"
                className={`rounded-lg border px-3 py-1.5 ${
                  !severity
                    ? "border-[#22D3EE] bg-[#22D3EE]/10 text-cyan-800"
                    : "border-slate-300 text-slate-700"
                }`}
              >
                All open
              </Link>
              <Link
                href="/dashboard/findings?severity=critical,high"
                className={`rounded-lg border px-3 py-1.5 ${
                  severity === "critical,high"
                    ? "border-[#22D3EE] bg-[#22D3EE]/10 text-cyan-800"
                    : "border-slate-300 text-slate-700"
                }`}
              >
                Critical / High
              </Link>
            </div>
          </div>

          {page.items.length === 0 ? (
            <p className="py-6 text-center text-sm text-slate-600">
              No open findings match this filter.
            </p>
          ) : (
            <ul className="divide-y divide-slate-200">
              {page.items.map((item) => (
                <li
                  key={item.fingerprint_id}
                  className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded bg-slate-200 px-2 py-0.5 text-xs font-medium text-slate-800">
                        {item.project_name}
                      </span>
                      <span className="font-mono text-xs font-semibold text-cyan-800">
                        {item.rule_id}
                      </span>
                      <span className="font-medium text-slate-900">{item.title}</span>
                    </div>
                    <p
                      className="mt-1 truncate font-mono text-xs text-slate-600"
                      title={`${item.path}${item.line ? `:${item.line}` : ""}`}
                    >
                      {item.path}
                      {item.line ? `:${item.line}` : ""}
                    </p>
                  </div>
                  <div className="flex items-center justify-between gap-3 sm:justify-end">
                    <SeverityBadge severity={item.severity} />
                    {item.scan_id && item.finding_id && (
                      <Link
                        href={`/findings/${item.scan_id}/${item.finding_id}`}
                        className="inline-flex items-center gap-1 text-xs font-medium text-violet-ink hover:underline"
                      >
                        Open evidence{" "}
                        <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                      </Link>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}

          {page.total > page.limit && (
            <nav
              aria-label="Findings pagination"
              className="flex items-center justify-between border-t border-slate-200 pt-4 text-xs"
            >
              <button
                type="button"
                disabled={page.offset === 0}
                onClick={() => setOffsetParam(Math.max(0, page.offset - page.limit))}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-slate-800 disabled:opacity-40"
              >
                Previous
              </button>
              <span className="text-slate-600 tabular-nums">
                Page {Math.floor(page.offset / page.limit) + 1} of{" "}
                {Math.ceil(page.total / page.limit)}
              </span>
              <button
                type="button"
                disabled={page.offset + page.limit >= page.total}
                onClick={() => setOffsetParam(page.offset + page.limit)}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-slate-800 disabled:opacity-40"
              >
                Next
              </button>
            </nav>
          )}
        </section>
      )}
    </AppShell>
  );
}

export default function DashboardFindingsRoute() {
  return (
    <Suspense
      fallback={
        <AppShell title="Open Findings">
          <p className="text-sm text-slate-600">Loading findings…</p>
        </AppShell>
      }
    >
      <DashboardFindingsContent />
    </Suspense>
  );
}
