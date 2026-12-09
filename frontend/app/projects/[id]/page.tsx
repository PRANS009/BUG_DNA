"use client";

import { Suspense, use, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { SeverityBadge } from "@/components/SeverityBadge";
import { api } from "@/lib/api";
import type { CIReviewToken, Project, PullRequestReview, SavedFinding, SavedScan } from "@/types/bugdna";
import type { ComparisonState, ScanComparison, ScanComparisonRow, TriageRecord, TriageStatus } from "@/types/bugdna";

function ProjectDetailContent({ id }: { id: string }) {
  const searchParams = useSearchParams();
  const initialScan = searchParams.get("scan") ?? "";
  const initialCompare = searchParams.get("compare") === "1";
  const initialBaseline = searchParams.get("baseline") ?? "";
  const initialCurrent = searchParams.get("current") ?? "";
  const initialState = (searchParams.get("state") as ComparisonState | "") ?? "";

  const [project, setProject] = useState<Project | null>(null);
  const [history, setHistory] = useState<SavedScan[]>([]);
  const [selected, setSelected] = useState(initialScan);
  const [findings, setFindings] = useState<SavedFinding[] | null>(null);
  const [offset, setOffset] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [compareOpen, setCompareOpen] = useState(initialCompare);
  const [baselineId, setBaselineId] = useState(initialBaseline);
  const [currentId, setCurrentId] = useState(initialCurrent);
  const [comparison, setComparison] = useState<ScanComparison | null>(null);
  const [comparisonBusy, setComparisonBusy] = useState(false);
  const [comparisonState, setComparisonState] = useState<ComparisonState | "">(initialState);
  const [comparisonSeverity, setComparisonSeverity] = useState("");
  const [comparisonPath, setComparisonPath] = useState("");
  const [comparisonOffset, setComparisonOffset] = useState(0);
  const [selectedComparison, setSelectedComparison] = useState<ScanComparisonRow | null>(null);
  const [triage, setTriage] = useState<TriageRecord | null>(null);
  const [triageStatus, setTriageStatus] = useState<TriageStatus>("open");
  const [triageNote, setTriageNote] = useState("");
  const [prReviews, setPrReviews] = useState<PullRequestReview[]>([]);
  const [prReviewsError, setPrReviewsError] = useState("");
  const [reviewDetail, setReviewDetail] = useState<PullRequestReview | null>(null);
  const [reviewDetailBusy, setReviewDetailBusy] = useState(false);
  const [ciToken, setCiToken] = useState<CIReviewToken | null>(null);
  const [tokenBusy, setTokenBusy] = useState(false);
  const [tokenMessage, setTokenMessage] = useState("");
  useEffect(() => {
    let active = true;
    Promise.all([api.project(id), api.projectScans(id)]).then(([p, scans]) => {
      if (active) {
        setProject(p);
        setHistory(scans);
        setSelected(initialScan && scans.some(s => s.id === initialScan) ? initialScan : (scans[0]?.id ?? ""));
        setCurrentId(initialCurrent && scans.some(s => s.id === initialCurrent) ? initialCurrent : (scans[0]?.id ?? ""));
        setBaselineId(initialBaseline && scans.some(s => s.id === initialBaseline) ? initialBaseline : (scans[1]?.id ?? ""));
      }
    }).catch(e => { if (active) setError(e.message); });
    api.projectReviews(id).then(reviews => { if (active) setPrReviews(reviews); }).catch(e => { if (active) setPrReviewsError(e.message); });
    return () => { active = false; };
  }, [id]);

  useEffect(() => {
    if (!selected) return;
    let active = true;
    setFindings(null);
    api.savedFindings(selected, offset).then(rows => {
      if (active) setFindings(rows);
    }).catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [selected, offset]);

  useEffect(() => {
    if (!compareOpen || !baselineId || !currentId) return;
    let active = true;
    setComparisonBusy(true);
    api.compareScans(id, baselineId, currentId, { state: comparisonState || undefined, severity: comparisonSeverity || undefined, path: comparisonPath || undefined, offset: comparisonOffset }).then(value => {
      if (active) setComparison(value);
    }).catch(e => { if (active) setError(e.message); }).finally(() => {
      if (active) setComparisonBusy(false);
    });
    return () => { active = false; };
  }, [id, compareOpen, baselineId, currentId, comparisonState, comparisonSeverity, comparisonPath, comparisonOffset]);

  useEffect(() => {
    const findingId = selectedComparison?.current?.finding_id ?? selectedComparison?.baseline?.finding_id;
    if (!findingId) return;
    let active = true;
    setTriage(null);
    api.getTriage(findingId).then(value => {
      if (!active) return;
      setTriage(value);
      setTriageStatus(value.status);
      setTriageNote(value.note ?? "");
    }).catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [selectedComparison]);

  async function scan() {
    setBusy(true);
    setError("");
    try {
      const saved = await api.scanProject(id);
      setHistory(previous => [saved, ...previous]);
      setOffset(0);
      setSelected(saved.id);
      setCurrentId(saved.id);
      setBaselineId(history[0]?.id ?? "");
      setComparison(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Scan failed");
    } finally {
      setBusy(false);
    }
  }

  async function createCIToken() {
    setTokenBusy(true);
    setTokenMessage("");
    try {
      setCiToken(await api.projectReviewToken(id));
      setTokenMessage("Copy this token to the GitHub repository secret BUGDNA_INGEST_TOKEN. It is shown only once.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not create the CI token");
    } finally {
      setTokenBusy(false);
    }
  }

  async function revokeCIToken() {
    setTokenBusy(true);
    setTokenMessage("");
    try {
      await api.revokeProjectReviewToken(id);
      setCiToken(null);
      setTokenMessage("The previous CI token has been revoked.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not revoke the CI token");
    } finally {
      setTokenBusy(false);
    }
  }

  async function openReview(reviewId: string) {
    setReviewDetailBusy(true);
    setReviewDetail(null);
    try {
      setReviewDetail(await api.projectReview(id, reviewId));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load the PR review");
    } finally {
      setReviewDetailBusy(false);
    }
  }

  const current = history.find(s => s.id === selected);
  return (
    <AppShell title={project?.name ?? "Project"} subtitle={project?.description}>
      {error && <p role="alert" className="mb-4 text-red-800">{error}</p>}
      {project && <section className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <code className="break-all text-sm text-slate-700">{project.local_path ?? "No local source configured"}</code>
          <button onClick={scan} disabled={busy || !project.local_path} className="rounded-lg bg-violet-700 text-white px-4 py-2 disabled:opacity-50">
            {busy ? "Scanning…" : "Scan project"}
          </button>
        </div>
        <section className="space-y-4 rounded-xl border border-slate-200 bg-surface p-5">
          <div className="flex flex-wrap items-start justify-between gap-3"><div><h2 className="text-xl font-semibold">Pull request reviews</h2><p className="mt-1 text-sm text-slate-600">Revision-bound CI reports ingested for this project. Reports include findings and coverage, not repository source files.</p></div>
            <div className="flex gap-2">{ciToken ? <button onClick={revokeCIToken} disabled={tokenBusy} className="rounded border border-red-900 px-3 py-2 text-sm text-red-800 disabled:opacity-50">Revoke CI token</button> : <button onClick={createCIToken} disabled={tokenBusy || !project.repo_url} className="rounded border border-violet-700 px-3 py-2 text-sm disabled:opacity-50">{tokenBusy ? "Working…" : "Create or rotate CI token"}</button>}</div>
          </div>
          {!project.repo_url && <p className="text-sm text-amber-800">Add this project's GitHub repository URL before configuring CI report ingestion.</p>}
          {ciToken && <div className="space-y-2 rounded-lg border border-violet-900 bg-canvas p-3"><p className="text-sm text-amber-900">{tokenMessage}</p><code className="block break-all rounded bg-slate-100 p-2 text-xs">{ciToken.token}</code><p className="text-xs text-slate-600">Add the secret and set the repository variable BUGDNA_API_URL to your BugDNA backend's HTTPS base URL. Reports upload only when both are configured in the workflow.</p><button onClick={() => navigator.clipboard.writeText(ciToken.token).then(() => setTokenMessage("Token copied. Save it as BUGDNA_INGEST_TOKEN; it will not be shown again after this page closes."))} className="rounded bg-slate-200 px-3 py-1.5 text-sm">Copy token</button></div>}
          {tokenMessage && !ciToken && <p role="status" className="text-sm text-slate-700">{tokenMessage}</p>}
          {prReviewsError ? <p role="status" className="text-sm text-amber-800">PR review history is unavailable: {prReviewsError}. Apply the latest database migration to enable it.</p> : prReviews.length === 0 ? <p className="text-sm text-slate-600">No CI review reports have been ingested yet. Configure the reusable Action to opt in to shared history.</p> : <div className="space-y-2">{prReviews.map(review => <div key={review.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 p-3"><div><p className="font-medium">PR #{review.pull_request_number} · {review.analysis_status} · comment {review.publication_status}</p><p className="font-mono text-xs text-slate-600">{review.repository} · {review.head_sha.slice(0, 12)} · {new Date(review.created_at).toLocaleString()}</p><p className="mt-1 text-xs text-slate-700">{review.summary.new} new · {review.summary.fixed_by_pr} fixed by PR · {review.summary.needs_review} needs review · {review.summary.fixed_since_previous_review} fixed since prior push</p></div><button onClick={() => openReview(review.id)} className="rounded border border-cyan-900 px-3 py-1.5 text-sm text-cyan-900">Open report</button></div>)}</div>}
          {reviewDetailBusy && <p role="status" className="text-sm">Loading report…</p>}
          {reviewDetail?.report && <div className="space-y-2 rounded-lg border border-cyan-900 bg-canvas p-3"><div className="flex justify-between"><h3 className="font-medium">PR #{reviewDetail.pull_request_number} full report</h3><button onClick={() => setReviewDetail(null)} aria-label="Close PR review">×</button></div><p className="text-xs text-slate-600">Base {reviewDetail.base_sha.slice(0, 12)} → head {reviewDetail.head_sha.slice(0, 12)} · {reviewDetail.analysis_status}</p>{Array.isArray(reviewDetail.report.findings) && reviewDetail.report.findings.length ? <ul className="space-y-2">{(reviewDetail.report.findings as Array<{state: string; severity: string; rule_id: string; path: string; line: number | null; title: string; explanation: string}>).filter(item => item.state === "new" || item.state === "needs_review").map((finding, index) => <li key={`${finding.rule_id}-${finding.path}-${index}`} className="rounded border border-slate-200 p-2 text-sm"><p><strong>{finding.severity} · {finding.rule_id}</strong> · <code>{finding.path}{finding.line ? `:${finding.line}` : ""}</code> · {finding.state.replaceAll("_", " ")}</p><p className="text-slate-700">{finding.title} — {finding.explanation}</p></li>)}</ul> : <p className="text-sm text-slate-600">This report has no actionable new findings. Open the downloadable artifact for the complete revision evidence.</p>}</div>}
        </section>
        <button onClick={() => setCompareOpen(value => !value)} disabled={history.length < 2} className="rounded-lg border border-cyan-800 px-4 py-2 text-cyan-800 disabled:opacity-40">
          {compareOpen ? "Hide comparison" : "Compare scans"}
        </button>
        {history.length < 2 && <p className="text-sm text-slate-600">Scan this project again to compare changes.</p>}
        {compareOpen && history.length >= 2 && <section className="space-y-5 rounded-xl border border-slate-200 bg-surface p-5">
          <div><h2 className="text-xl font-semibold">Scan comparison and triage</h2><p className="mt-1 text-sm text-slate-600">Findings are paired one-to-one by BugDNA fingerprint, file and symbol. Line movement alone does not break a match.</p></div>
          <div className="grid gap-4 md:grid-cols-2">
            <label className="space-y-1 text-sm">Baseline scan<select value={baselineId} onChange={e => { const value = e.target.value; setBaselineId(value); if (value === currentId) setCurrentId(history.find(s => s.id !== value)?.id ?? ""); setComparisonOffset(0); }} className="block w-full rounded-lg bg-slate-200 p-2">{history.filter(s => s.id !== currentId).map(s => <option key={s.id} value={s.id}>{new Date(s.started_at).toLocaleString()} · {s.status} · {s.snapshot_revision?.slice(0, 20) ?? "revision unavailable"}</option>)}</select></label>
            <label className="space-y-1 text-sm">Current scan<select value={currentId} onChange={e => { const value = e.target.value; setCurrentId(value); if (value === baselineId) setBaselineId(history.find(s => s.id !== value)?.id ?? ""); setComparisonOffset(0); }} className="block w-full rounded-lg bg-slate-200 p-2">{history.filter(s => s.id !== baselineId).map(s => <option key={s.id} value={s.id}>{new Date(s.started_at).toLocaleString()} · {s.status} · {s.snapshot_revision?.slice(0, 20) ?? "revision unavailable"}</option>)}</select></label>
          </div>
          {comparisonBusy ? <p role="status">Comparing saved findings…</p> : comparison && <>
          <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">{(["new", "still_present", "resolved", "needs_review"] as ComparisonState[]).map(state => <button key={state} onClick={() => { setComparisonState(comparisonState === state ? "" : state); setComparisonOffset(0); }} aria-pressed={comparisonState === state} className={`rounded-lg border p-3 text-left ${comparisonState === state ? "border-cyan-400 bg-cyan-100/40" : "border-slate-300 bg-canvas"}`}><span className="block text-xs uppercase text-slate-600">{state.replaceAll("_", " ")}</span><strong className="text-2xl">{comparison.summary[state] ?? 0}</strong></button>)}</div>
            <div className="flex flex-wrap gap-3"><select aria-label="Filter comparison state" value={comparisonState} onChange={e => {setComparisonState(e.target.value as ComparisonState | ""); setComparisonOffset(0);}} className="rounded-lg bg-slate-200 p-2"><option value="">All states</option><option value="new">New</option><option value="reintroduced">Reintroduced</option><option value="still_present">Still present</option><option value="resolved">Resolved</option><option value="needs_review">Needs review</option></select><select aria-label="Filter severity" value={comparisonSeverity} onChange={e => {setComparisonSeverity(e.target.value); setComparisonOffset(0);}} className="rounded-lg bg-slate-200 p-2"><option value="">All severities</option>{["critical", "high", "medium", "low", "informational"].map(s => <option key={s}>{s}</option>)}</select><input aria-label="Filter file path" placeholder="Filter file path" value={comparisonPath} onChange={e => {setComparisonPath(e.target.value); setComparisonOffset(0);}} className="min-w-52 rounded-lg bg-slate-200 p-2" /></div>
            {comparison.results.length === 0 ? <p className="text-slate-600">No findings changed in this comparison.</p> : <div className="overflow-x-auto"><table className="w-full min-w-[700px] text-left text-sm"><thead className="text-slate-600"><tr><th className="p-2">State</th><th className="p-2">Severity</th><th className="p-2">Rule</th><th className="p-2">File</th><th className="p-2">Symbol</th><th className="p-2">Triage</th></tr></thead><tbody>{comparison.results.map(row => <tr key={row.id} className="cursor-pointer border-t border-slate-200 hover:bg-slate-200/50" onClick={() => setSelectedComparison(row)}><td className="p-2 capitalize">{row.state.replaceAll("_", " ")}</td><td className="p-2"><SeverityBadge severity={row.severity} /></td><td className="p-2">{row.rule_id}</td><td className="p-2 font-mono">{row.path}</td><td className="p-2">{row.symbol ?? "—"}</td><td className="p-2">{row.triage?.status?.replaceAll("_", " ") ?? "Open"}</td></tr>)}</tbody></table><nav className="mt-3 flex items-center gap-4 text-sm"><button disabled={comparisonOffset === 0} onClick={() => setComparisonOffset(Math.max(0, comparisonOffset - comparison.limit))} className="disabled:opacity-40">Previous</button><span>{comparisonOffset + 1}–{Math.min(comparisonOffset + comparison.results.length, comparison.total)} of {comparison.total}</span><button disabled={comparisonOffset + comparison.limit >= comparison.total} onClick={() => setComparisonOffset(comparisonOffset + comparison.limit)} className="disabled:opacity-40">Next</button></nav></div>}
            {selectedComparison && <div className="space-y-4 rounded-lg border border-violet-800/50 bg-canvas p-4">
              <div className="flex items-start justify-between gap-3"><div><h3 className="font-semibold">{selectedComparison.rule_id} · {selectedComparison.title}</h3><p className="font-mono text-xs text-slate-600">{selectedComparison.path} {selectedComparison.symbol ? `· ${selectedComparison.symbol}` : ""}</p></div><button onClick={() => setSelectedComparison(null)} aria-label="Close finding detail">×</button></div>
              <p className="text-sm text-slate-700">{selectedComparison.explanation}</p>
              <div className="grid gap-3 md:grid-cols-2">{([ ["Baseline", selectedComparison.baseline], ["Current", selectedComparison.current] ] as const).map(([label, loc]) => <div key={label} className="rounded bg-slate-100 p-3"><p className="text-xs uppercase text-slate-600">{label} location</p>{loc ? <><p className="font-mono text-sm">{loc.path}:{loc.line}-{loc.end_line}</p><pre className="mt-2 whitespace-pre-wrap text-xs text-slate-700">{loc.evidence}</pre></> : <p className="text-sm text-slate-500">No occurrence in this scan.</p>}</div>)}</div>
              <div className="space-y-2 border-t border-slate-200 pt-3"><h4 className="font-medium">Developer triage</h4>{triage ? <><div className="flex flex-wrap gap-2"><select value={triageStatus} onChange={e => setTriageStatus(e.target.value as TriageStatus)} className="rounded bg-slate-200 p-2">{([["open", "Open"], ["investigating", "Investigating"], ["accepted_risk", "Accepted risk"], ["false_positive", "False positive"]] as const).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select><input value={triageNote} onChange={e => setTriageNote(e.target.value)} maxLength={2000} placeholder="Optional note" className="min-w-52 flex-1 rounded bg-slate-200 p-2" /><button onClick={async () => { const findingId = selectedComparison.current?.finding_id ?? selectedComparison.baseline?.finding_id; if (!findingId) return; const value = await api.updateTriage(findingId, triageStatus, triageNote); setTriage(value); setComparison(previous => previous ? { ...previous, results: previous.results.map(item => item.id === selectedComparison.id ? { ...item, triage: { status: value.status, note: value.note, actor_id: value.actor_id, updated_at: value.updated_at } } : item) } : previous); }} className="rounded bg-violet-700 text-white px-3 py-2">Save triage</button></div><ul className="space-y-1 text-xs text-slate-600">{triage.history.map((event, index) => <li key={`${event.created_at}-${index}`}>{new Date(event.created_at).toLocaleString()} · {event.previous_status ?? "none"} → {event.status} · actor {event.actor_id}{event.note ? ` · ${event.note}` : ""}</li>)}</ul></> : <p className="text-sm text-slate-600">Loading triage history…</p>}</div>
            </div>}
          </>}
        </section>}
        {!current ? <p className="text-slate-600">This project has no saved scans.</p> : <>
          <label className="block space-y-2">
            <span>Scan history</span>
            <select value={selected} onChange={e => {setSelected(e.target.value); setOffset(0); setError("");}} className="block max-w-full rounded-lg bg-slate-200 p-2">
              {history.map(s => <option key={s.id} value={s.id}>{new Date(s.started_at).toLocaleString()} · {s.status} · {s.id.slice(0,8)}</option>)}
            </select>
          </label>
          <p>{current.summary.parsed_files} files parsed · {current.summary.failed_files} failed · {current.summary.skipped_files} skipped</p>
          <h2 className="text-lg font-semibold">Saved findings</h2>
          {findings === null ? <p aria-live="polite">{error ? "Findings unavailable." : "Loading findings…"}</p> :
            findings.length === 0 ? <p>No findings on this page.</p> :
            findings.map(f => <details key={f.id} className="rounded-lg border border-slate-300 bg-surface p-4">
              <summary className="cursor-pointer">{f.title} · <SeverityBadge severity={f.severity} /> · <code>{f.path}:{f.line}</code></summary>
              <div className="mt-4 space-y-2 text-sm text-slate-700">
                <p>{f.rule_id} · {f.lifecycle} · {f.historical_occurrences} occurrences</p>
                <p>{f.evidence}</p><p>{f.recommendation}</p>
                <p className="break-all font-mono">BugDNA {f.exact_fingerprint}</p>
                <Link href={`/findings/${current.id}/${f.id}`} className="inline-block text-xs font-medium text-cyan-800 hover:underline">Open evidence & fix tools →</Link>
              </div>
            </details>)}
          <nav aria-label="Finding pages" className="flex gap-5 text-sm">
            <button disabled={!offset} onClick={() => setOffset(offset - 25)} className="disabled:opacity-40">Previous</button>
            <span>Page {1 + offset / 25}</span>
            <button disabled={findings?.length !== 25} onClick={() => setOffset(offset + 25)} className="disabled:opacity-40">Next</button>
          </nav>
        </>}
      </section>}
      {!project && !error && <p role="status">Loading project…</p>}
    </AppShell>
  );
}

export default function ProjectPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return (
    <Suspense fallback={<AppShell title="Project"><p role="status">Loading project…</p></AppShell>}>
      <ProjectDetailContent id={id} />
    </Suspense>
  );
}
