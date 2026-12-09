"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";

type GitHubStatus = {
  webhook_configured: boolean;
  app_configured: boolean;
  app_slug: string | null;
  manage_access_url: string | null;
};

type GitHubAccount = {
  connected: boolean;
  github_username: string | null;
  installation_id: string | null;
  manage_access_url: string | null;
};

type AppRepository = {
  id: string;
  name: string;
  owner: string;
  full_name: string;
  private: boolean;
  html_url: string;
  default_branch: string;
  via_installation: boolean;
};

type PullRequestItem = {
  number: number;
  title: string;
  head_sha: string;
  html_url: string;
  author: string;
};

type IntegrationItem = {
  id: string;
  repo_full_name: string;
  created_at: string;
};

type PRReview = {
  id: string;
  repo_full_name: string;
  pr_number: number;
  commit_sha: string;
  status: string;
  summary: string;
  findings: Array<{
    file_path: string;
    line: number;
    category: string;
    severity: string;
    message: string;
  }>;
  comment_preview: string;
  comments_published: boolean;
  created_at: string;
};

const OAUTH_STATUS_MESSAGES: Record<
  string,
  { tone: "success" | "warning" | "error"; text: string }
> = {
  connected: {
    tone: "success",
    text: "GitHub connected. Choose a repository below to inspect open pull requests.",
  },
  cancelled: {
    tone: "warning",
    text: "GitHub authorization was cancelled. No repositories were connected.",
  },
  needs_installation: {
    tone: "warning",
    text: "GitHub signed in, but the BugDNA App has no repository access yet. Choose repositories on GitHub to continue.",
  },
  already_linked: {
    tone: "error",
    text: "This GitHub account is already linked to another BugDNA user. Both accounts were preserved.",
  },
  pending_approval: {
    tone: "warning",
    text: "Your organization admin must approve the BugDNA App installation before repositories appear here.",
  },
  invalid_state: {
    tone: "error",
    text: "GitHub authorization expired or could not be verified. Please try Connect with GitHub again.",
  },
  error: {
    tone: "error",
    text: "GitHub authorization could not be completed. Please try again or use manual connection below.",
  },
};

function GitHubOnboardingContent() {
  const searchParams = useSearchParams();
  const oauthStatusParam = searchParams.get("github_status") || "";

  const [status, setStatus] = useState<GitHubStatus | null>(null);
  const [account, setAccount] = useState<GitHubAccount | null>(null);
  const [repositories, setRepositories] = useState<AppRepository[]>([]);
  const [repoSearch, setRepoSearch] = useState("");
  const [selectedRepo, setSelectedRepo] = useState("");
  const [pulls, setPulls] = useState<PullRequestItem[]>([]);
  const [prSearch, setPrSearch] = useState("");
  const [pullsLoading, setPullsLoading] = useState(false);
  const [selectedPR, setSelectedPR] = useState<number | null>(null);

  const [integrations, setIntegrations] = useState<IntegrationItem[]>([]);
  const [reviews, setReviews] = useState<PRReview[]>([]);
  const [activeReview, setActiveReview] = useState<PRReview | null>(null);
  const [localPrPreview, setLocalPrPreview] = useState<{
    mode: string;
    repo_full_name: string;
    pr_number: number;
    title: string;
    status: string;
    summary: string;
  } | null>(null);

  const [loading, setLoading] = useState(true);
  const [connectingOAuth, setConnectingOAuth] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);
  const [analyzingPR, setAnalyzingPR] = useState(false);
  const [publishingId, setPublishingId] = useState<string | null>(null);
  const [sessionExpired, setSessionExpired] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [noticeMsg, setNoticeMsg] = useState<string | null>(null);

  // Manual fallback state
  const [manualRepo, setManualRepo] = useState("");
  const [manualToken, setManualToken] = useState("");
  const [manualSaving, setManualSaving] = useState(false);
  const [snapshotRepo, setSnapshotRepo] = useState("");
  const [snapshotPR, setSnapshotPR] = useState(1);
  const [snapshotSha, setSnapshotSha] = useState("head");
  const [snapshotPath, setSnapshotPath] = useState("app/main.py");
  const [snapshotCode, setSnapshotCode] = useState(
    "def get_item(items, idx):\n    return items[idx]\n"
  );

  const handleAuthError = useCallback((err: unknown): boolean => {
    if (
      err instanceof Error &&
      /authentication required|invalid or expired|not authenticated|http 401/i.test(
        err.message
      )
    ) {
      setSessionExpired(true);
      return true;
    }
    return false;
  }, []);

  const loadPulls = useCallback(
    async (fullName: string) => {
      const [owner, repo] = fullName.split("/");
      if (!owner || !repo) return;
      setPullsLoading(true);
      setErrorMsg(null);
      try {
        const list = await api.githubRepoPulls(owner, repo);
        setPulls(list);
        setSelectedPR(list.length > 0 ? list[0].number : null);
      } catch (err) {
        if (!handleAuthError(err)) {
          setErrorMsg(
            err instanceof Error ? err.message : "Could not load pull requests."
          );
          setPulls([]);
          setSelectedPR(null);
        }
      } finally {
        setPullsLoading(false);
      }
    },
    [handleAuthError]
  );

  const loadWorkspace = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const st = await api.githubStatus();
      setStatus(st);

      const [acct, manualList, reviewList] = await Promise.all([
        api.githubAccount(),
        api.githubIntegrations(),
        api.githubPRReviews(),
      ]);

      setSessionExpired(false);
      setAccount(acct);
      setIntegrations(manualList);
      const typedReviews = reviewList as unknown as PRReview[];
      setReviews(typedReviews);
      if (typedReviews.length > 0 && !activeReview) {
        setActiveReview(typedReviews[0]);
      }
      if (manualList.length > 0 && !snapshotRepo) {
        setSnapshotRepo(manualList[0].repo_full_name);
      }

      if (acct.connected) {
        try {
          const repos = await api.githubAppRepositories();
          setRepositories(repos);
          if (repos.length > 0) {
            const firstRepo = repos[0].full_name;
            setSelectedRepo(firstRepo);
            void loadPulls(firstRepo);
          }
        } catch (repoErr) {
          if (!handleAuthError(repoErr)) {
            setErrorMsg(
              repoErr instanceof Error
                ? repoErr.message
                : "Could not load GitHub repositories."
            );
          }
        }
      } else {
        setRepositories([]);
        setSelectedRepo("");
        setPulls([]);
        setSelectedPR(null);
      }
    } catch (err) {
      if (!handleAuthError(err)) {
        setErrorMsg(
          err instanceof Error ? err.message : "Failed to load GitHub status."
        );
      }
    } finally {
      setLoading(false);
    }
  }, [activeReview, handleAuthError, loadPulls, snapshotRepo]);

  useEffect(() => {
    void loadWorkspace();
    api
      .bugMemoryDemo()
      .then((res) => {
        const preview = res.pr_preview as
          | {
              mode: string;
              repo_full_name: string;
              pr_number: number;
              title: string;
              status: string;
              summary: string;
            }
          | undefined;
        if (preview) setLocalPrPreview(preview);
      })
      .catch(() => {
        // optional local preview
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!account?.connected) return;
    const onFocus = () => {
      api
        .githubAppRepositories()
        .then((repos) => {
          setRepositories(repos);
        })
        .catch(() => {
          // Keep current state on background refresh failure
        });
    };
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [account?.connected]);

  const filteredRepos = useMemo(() => {
    const q = repoSearch.trim().toLowerCase();
    if (!q) return repositories;
    return repositories.filter((r) => r.full_name.toLowerCase().includes(q));
  }, [repoSearch, repositories]);

  const filteredPulls = useMemo(() => {
    const q = prSearch.trim().toLowerCase();
    if (!q) return pulls;
    return pulls.filter(
      (pr) =>
        `#${pr.number}`.includes(q) || pr.title.toLowerCase().includes(q)
    );
  }, [prSearch, pulls]);

  const handleConnectWithGitHub = async () => {
    setConnectingOAuth(true);
    setErrorMsg(null);
    try {
      const { authorize_url } = await api.githubStartOAuth();
      window.location.assign(authorize_url);
    } catch (err) {
      if (!handleAuthError(err)) {
        setErrorMsg(
          err instanceof Error
            ? err.message
            : "Could not start GitHub authorization."
        );
      }
      setConnectingOAuth(false);
    }
  };

  const handleDisconnect = async () => {
    setDisconnecting(true);
    setErrorMsg(null);
    setNoticeMsg(null);
    try {
      await api.githubDisconnect();
      setAccount({
        connected: false,
        github_username: null,
        installation_id: null,
        manage_access_url: status?.manage_access_url ?? null,
      });
      setRepositories([]);
      setSelectedRepo("");
      setPulls([]);
      setSelectedPR(null);
      setNoticeMsg("GitHub account disconnected.");
    } catch (err) {
      if (!handleAuthError(err)) {
        setErrorMsg(
          err instanceof Error ? err.message : "Failed to disconnect GitHub."
        );
      }
    } finally {
      setDisconnecting(false);
    }
  };

  const handleSelectRepo = (fullName: string) => {
    setSelectedRepo(fullName);
    void loadPulls(fullName);
  };

  const handleAnalyzeSelectedPR = async () => {
    if (!selectedRepo || selectedPR === null) return;
    setAnalyzingPR(true);
    setErrorMsg(null);
    setNoticeMsg(null);
    try {
      const result = (await api.githubAnalyzeRemotePR({
        repo_full_name: selectedRepo,
        pr_number: selectedPR,
      })) as unknown as PRReview;
      setActiveReview(result);
      setReviews((prev) => [result, ...prev.filter((r) => r.id !== result.id)]);
      setNoticeMsg(
        `Analyzed ${selectedRepo}#${selectedPR}. Comments remain in preview until you approve publishing.`
      );
    } catch (err) {
      if (!handleAuthError(err)) {
        setErrorMsg(
          err instanceof Error ? err.message : "Pull request analysis failed."
        );
      }
    } finally {
      setAnalyzingPR(false);
    }
  };

  const handlePublishReview = async (reviewId: string) => {
    setPublishingId(reviewId);
    setErrorMsg(null);
    try {
      const updated = (await api.githubPublishPR(
        reviewId,
        true
      )) as unknown as PRReview;
      setActiveReview(updated);
      setReviews((prev) =>
        prev.map((r) => (r.id === updated.id ? updated : r))
      );
      setNoticeMsg("PR comments approved and marked published.");
    } catch (err) {
      if (!handleAuthError(err)) {
        setErrorMsg(
          err instanceof Error ? err.message : "Failed to publish comments."
        );
      }
    } finally {
      setPublishingId(null);
    }
  };

  const handleManualConnect = async (e: React.FormEvent) => {
    e.preventDefault();
    setManualSaving(true);
    setErrorMsg(null);
    setNoticeMsg(null);
    try {
      const created = await api.githubConnect(manualRepo.trim(), manualToken.trim());
      setIntegrations((prev) => [
        created,
        ...prev.filter((i) => i.repo_full_name !== created.repo_full_name),
      ]);
      setSnapshotRepo(created.repo_full_name);
      setManualRepo("");
      setManualToken("");
      setNoticeMsg(`Connected ${created.repo_full_name} manually.`);
    } catch (err) {
      if (!handleAuthError(err)) {
        setErrorMsg(
          err instanceof Error ? err.message : "Manual connection failed."
        );
      }
    } finally {
      setManualSaving(false);
    }
  };

  const handleManualAnalyze = async (e: React.FormEvent) => {
    e.preventDefault();
    setAnalyzingPR(true);
    setErrorMsg(null);
    setNoticeMsg(null);
    try {
      const result = (await api.githubAnalyzePR({
        repo_full_name: snapshotRepo.trim(),
        pr_number: Number(snapshotPR),
        commit_sha: snapshotSha.trim() || "head",
        changed_files: [{ path: snapshotPath.trim(), content: snapshotCode }],
      })) as unknown as PRReview;
      setActiveReview(result);
      setReviews((prev) => [result, ...prev.filter((r) => r.id !== result.id)]);
      setNoticeMsg(
        `Analyzed snapshot for ${snapshotRepo}#${snapshotPR}. Comments stay in preview until approved.`
      );
    } catch (err) {
      if (!handleAuthError(err)) {
        setErrorMsg(
          err instanceof Error ? err.message : "Snapshot analysis failed."
        );
      }
    } finally {
      setAnalyzingPR(false);
    }
  };

  const oauthBanner = oauthStatusParam
    ? OAUTH_STATUS_MESSAGES[oauthStatusParam] ?? OAUTH_STATUS_MESSAGES.error
    : null;

  const manageUrl =
    account?.manage_access_url || status?.manage_access_url || null;

  return (
    <main className="min-h-screen bg-canvas text-ink px-6 py-10">
      <div className="mx-auto max-w-4xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-violet-ink">
              GitHub PR Guardian
            </p>
            <h1 className="mt-1 text-2xl font-bold tracking-tight text-ink">
              Review pull requests with BugDNA
            </h1>
          </div>
          <div className="flex items-center gap-3 text-sm">
            <Link
              href="/dashboard"
              className="rounded-lg border border-border-subtle bg-surface px-3 py-1.5 font-medium text-ink hover:bg-surface-muted focus:outline-none focus:ring-2 focus:ring-violet-600"
            >
              Dashboard
            </Link>
          </div>
        </div>

        {sessionExpired && (
          <div className="rounded-xl border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950 flex items-center justify-between gap-4">
            <span>
              Your BugDNA session has expired. Sign in to connect GitHub or
              inspect repositories.
            </span>
            <Link
              href="/login?next=/github"
              className="shrink-0 rounded-lg bg-violet-700 px-4 py-2 font-semibold text-white hover:bg-violet-800 focus:outline-none focus:ring-2 focus:ring-violet-600"
            >
              Sign in again
            </Link>
          </div>
        )}

        {oauthBanner && (
          <div
            role="status"
            className={`rounded-xl border p-4 text-sm ${
              oauthBanner.tone === "success"
                ? "border-emerald-300 bg-emerald-50 text-emerald-950"
                : oauthBanner.tone === "warning"
                ? "border-amber-300 bg-amber-50 text-amber-950"
                : "border-rose-300 bg-rose-50 text-rose-950"
            }`}
          >
            {oauthBanner.text}
          </div>
        )}

        {errorMsg && (
          <div
            role="alert"
            className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-300 bg-rose-50 p-4 text-sm text-rose-950"
          >
            <span>{errorMsg}</span>
            <button
              type="button"
              onClick={() => void loadWorkspace()}
              className="shrink-0 rounded-lg border border-rose-300 bg-white px-3 py-1.5 text-xs font-semibold text-rose-900 hover:bg-rose-100 focus:outline-none focus:ring-2 focus:ring-rose-500"
            >
              Retry
            </button>
          </div>
        )}

        {noticeMsg && (
          <div
            role="status"
            className="rounded-xl border border-emerald-300 bg-emerald-50 p-4 text-sm text-emerald-950"
          >
            {noticeMsg}
          </div>
        )}

        {/* Primary Onboarding / Connected Picker */}
        <section className="rounded-2xl border border-border-subtle bg-surface p-6 shadow-sm space-y-5">
          {loading ? (
            <p className="text-sm text-muted">Loading GitHub connection...</p>
          ) : !account?.connected ? (
            <div className="space-y-4">
              <div>
                <h2 className="text-lg font-semibold text-ink">
                  Connect your GitHub account
                </h2>
                <p className="mt-1 text-sm text-muted">
                  Choose which repositories BugDNA can read. Then select a pull
                  request to review its changed files.
                </p>
              </div>

              {status && !status.app_configured ? (
                <div className="space-y-3">
                  <button
                    type="button"
                    disabled
                    className="inline-flex cursor-not-allowed items-center justify-center rounded-xl bg-violet-700 px-5 py-2.5 text-sm font-semibold text-white opacity-50"
                  >
                    Connect GitHub
                  </button>
                  <p className="text-xs text-muted">
                    GitHub connection is currently unavailable on this server. You
                    can use the manual token option under <strong>Advanced</strong>{" "}
                    below.
                  </p>
                </div>
              ) : (
                <button
                  type="button"
                  onClick={handleConnectWithGitHub}
                  disabled={connectingOAuth || sessionExpired}
                  className="inline-flex items-center justify-center rounded-xl bg-violet-700 px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-violet-800 disabled:opacity-50 focus:outline-none focus:ring-2 focus:ring-violet-600 focus:ring-offset-2"
                >
                  {connectingOAuth
                    ? "Redirecting to GitHub..."
                    : "Connect GitHub"}
                </button>
              )}
            </div>
          ) : (
            <div className="space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border-subtle pb-4">
                <div>
                  <p className="text-sm font-semibold text-ink">
                    Connected as @{account.github_username}
                  </p>
                  <p className="text-xs text-muted">
                    Only repositories shared with both your GitHub user and the
                    BugDNA App installation are listed.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-3">
                  {manageUrl && (
                    <a
                      href={manageUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="rounded-lg border border-border-subtle bg-canvas px-3 py-1.5 text-xs font-medium text-cyan-800 hover:underline focus:outline-none focus:ring-2 focus:ring-violet-600"
                    >
                      Manage repository access
                    </a>
                  )}
                  <button
                    type="button"
                    onClick={handleDisconnect}
                    disabled={disconnecting}
                    className="rounded-lg border border-border-subtle bg-canvas px-3 py-1.5 text-xs font-medium text-ink hover:bg-surface-muted disabled:opacity-50 focus:outline-none focus:ring-2 focus:ring-violet-600"
                  >
                    {disconnecting ? "Disconnecting..." : "Disconnect"}
                  </button>
                </div>
              </div>

              <div className="grid gap-5 md:grid-cols-2">
                {/* Searchable Vercel-style repository picker */}
                <div className="space-y-2">
                  <label
                    htmlFor="repo-search"
                    className="block text-sm font-medium text-ink"
                  >
                    Select a repository
                  </label>
                  <input
                    id="repo-search"
                    type="search"
                    value={repoSearch}
                    onChange={(e) => setRepoSearch(e.target.value)}
                    placeholder="Search repositories..."
                    className="w-full rounded-lg border border-border-subtle bg-canvas px-3 py-2 text-sm text-ink focus:border-violet-600 focus:outline-none focus:ring-2 focus:ring-violet-600/20"
                  />
                  {repositories.length === 0 ? (
                    <p className="rounded-lg border border-dashed border-border-subtle p-4 text-xs text-muted">
                      No repositories
                    </p>
                  ) : filteredRepos.length === 0 ? (
                    <p className="rounded-lg border border-dashed border-border-subtle p-3 text-xs text-muted">
                      No repositories match your filter.
                    </p>
                  ) : (
                    <ul
                      aria-label="Accessible repositories"
                      className="max-h-60 divide-y divide-border-subtle overflow-y-auto rounded-lg border border-border-subtle bg-canvas"
                    >
                      {filteredRepos.map((repo) => {
                        const isSelected = repo.full_name === selectedRepo;
                        return (
                          <li
                            key={repo.id || repo.full_name}
                            className={`flex items-center justify-between gap-3 px-3 py-2.5 text-sm ${
                              isSelected ? "bg-violet-50/70" : ""
                            }`}
                          >
                            <div className="min-w-0">
                              <p className="truncate font-medium text-ink">
                                {repo.name || repo.full_name}
                              </p>
                              <div className="flex items-center gap-2 text-xs text-muted">
                                <span className="truncate">{repo.owner}</span>
                                <span>·</span>
                                <span className="rounded bg-surface px-1.5 py-0.5 text-[11px] font-medium text-ink border border-border-subtle">
                                  {repo.private ? "Private" : "Public"}
                                </span>
                              </div>
                            </div>
                            <button
                              type="button"
                              onClick={() => handleSelectRepo(repo.full_name)}
                              className={`shrink-0 rounded-lg px-3 py-1.5 text-xs font-semibold transition focus:outline-none focus:ring-2 focus:ring-violet-600 ${
                                isSelected
                                  ? "bg-violet-700 text-white"
                                  : "border border-border-subtle bg-surface text-ink hover:bg-surface-muted"
                              }`}
                            >
                              {isSelected ? "Selected" : "Select"}
                            </button>
                          </li>
                        );
                      })}
                    </ul>
                  )}

                  {manageUrl && (
                    <div className="pt-1">
                      <a
                        href={manageUrl}
                        target="_blank"
                        rel="noreferrer"
                        className="text-xs font-medium text-cyan-800 hover:underline"
                      >
                        Missing a private repo? Manage GitHub access.
                      </a>
                    </div>
                  )}
                </div>

                {/* Searchable pull request picker */}
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <label
                      htmlFor="pr-search"
                      className="block text-sm font-medium text-ink"
                    >
                      Select pull request
                    </label>
                    {selectedRepo && (
                      <button
                        type="button"
                        onClick={() => void loadPulls(selectedRepo)}
                        className="text-xs font-medium text-cyan-800 hover:underline"
                      >
                        Refresh
                      </button>
                    )}
                  </div>

                  <input
                    id="pr-search"
                    type="search"
                    value={prSearch}
                    onChange={(e) => setPrSearch(e.target.value)}
                    placeholder="Search pull requests by # or title..."
                    className="w-full rounded-lg border border-border-subtle bg-canvas px-3 py-2 text-sm text-ink focus:border-violet-600 focus:outline-none focus:ring-2 focus:ring-violet-600/20"
                  />

                  {!selectedRepo ? (
                    <p className="rounded-lg border border-dashed border-border-subtle p-3 text-xs text-muted">
                      Select a repository to view open pull requests.
                    </p>
                  ) : pullsLoading ? (
                    <p className="text-xs text-muted">
                      Loading open pull requests...
                    </p>
                  ) : pulls.length === 0 ? (
                    <div className="rounded-lg border border-dashed border-border-subtle p-4 text-sm text-muted space-y-2">
                      <p>No open PRs</p>
                      <a
                        href={`https://github.com/${selectedRepo}/pulls`}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-block text-xs font-medium text-cyan-800 hover:underline"
                      >
                        Open Pull requests on GitHub →
                      </a>
                    </div>
                  ) : filteredPulls.length === 0 ? (
                    <p className="rounded-lg border border-dashed border-border-subtle p-3 text-xs text-muted">
                      No open PRs match your filter.
                    </p>
                  ) : (
                    <div className="space-y-3">
                      <ul
                        aria-label="Open pull requests"
                        className="max-h-48 divide-y divide-border-subtle overflow-y-auto rounded-lg border border-border-subtle bg-canvas"
                      >
                        {filteredPulls.map((pr) => {
                          const isSelected = pr.number === selectedPR;
                          return (
                            <li key={pr.number}>
                              <button
                                type="button"
                                onClick={() => setSelectedPR(pr.number)}
                                className={`flex w-full items-start gap-2 px-3 py-2 text-left text-sm transition ${
                                  isSelected
                                    ? "bg-violet-50 font-semibold text-violet-ink"
                                    : "text-ink hover:bg-surface-muted"
                                }`}
                              >
                                <span className="shrink-0 font-mono text-xs text-muted">
                                  #{pr.number}
                                </span>
                                <span className="line-clamp-2">{pr.title}</span>
                              </button>
                            </li>
                          );
                        })}
                      </ul>
                      <button
                        type="button"
                        onClick={handleAnalyzeSelectedPR}
                        disabled={analyzingPR || selectedPR === null}
                        className="w-full rounded-xl bg-violet-700 px-4 py-2 text-sm font-semibold text-white hover:bg-violet-800 disabled:opacity-50 focus:outline-none focus:ring-2 focus:ring-violet-600"
                      >
                        {analyzingPR
                          ? "Analyzing pull request..."
                          : "Analyze pull request"}
                      </button>
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}
        </section>

        {/* Active PR Review Preview */}
        {activeReview && (
          <section className="rounded-2xl border border-border-subtle bg-surface p-6 shadow-sm space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-base font-semibold text-ink">
                  Latest analysis: {activeReview.repo_full_name} #
                  {activeReview.pr_number}
                </h2>
                <p className="text-xs text-muted">
                  Commit {activeReview.commit_sha.slice(0, 7)} ·{" "}
                  {activeReview.summary}
                </p>
              </div>
              {activeReview.comments_published ? (
                <span className="rounded-full bg-emerald-100 px-3 py-1 text-xs font-semibold text-emerald-900">
                  Comments published
                </span>
              ) : (
                <button
                  type="button"
                  onClick={() => void handlePublishReview(activeReview.id)}
                  disabled={publishingId === activeReview.id}
                  className="rounded-lg bg-violet-700 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-violet-800 disabled:opacity-50"
                >
                  {publishingId === activeReview.id
                    ? "Publishing..."
                    : "Approve & publish comments"}
                </button>
              )}
            </div>

            {activeReview.findings.length > 0 && (
              <ul className="space-y-2">
                {activeReview.findings.map((f, idx) => (
                  <li
                    key={`${f.file_path}-${f.line}-${idx}`}
                    className="rounded-lg border border-border-subtle bg-canvas px-3 py-2 text-xs"
                  >
                    <span className="font-mono font-semibold text-violet-ink">
                      {f.file_path}:{f.line}
                    </span>{" "}
                    <span className="uppercase text-muted">[{f.severity}]</span>{" "}
                    — {f.message}
                  </li>
                ))}
              </ul>
            )}

            <pre className="overflow-x-auto rounded-lg border border-border-subtle bg-canvas p-3 text-xs text-ink whitespace-pre-wrap">
              {activeReview.comment_preview}
            </pre>
          </section>
        )}

        {/* Local Bug Memory PR Check Preview (works without GitHub credentials) */}
        {localPrPreview && !activeReview && (
          <section className="rounded-2xl border border-border-subtle bg-surface p-6 shadow-sm space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <span className="inline-block rounded-full bg-violet-100 px-2.5 py-0.5 text-xs font-semibold text-violet-900">
                  {localPrPreview.mode}
                </span>
                <h2 className="mt-1 text-base font-semibold text-ink">
                  {localPrPreview.repo_full_name} #{localPrPreview.pr_number} —{" "}
                  {localPrPreview.title}
                </h2>
              </div>
              <Link
                href="/bug-memory"
                className="rounded-lg border border-border-subtle bg-canvas px-3 py-1.5 text-xs font-semibold text-violet-ink hover:bg-surface-muted"
              >
                Open evidence
              </Link>
            </div>
            <p className="text-sm text-muted">{localPrPreview.summary}</p>
          </section>
        )}

        {/* How it works */}
        <section className="rounded-2xl border border-border-subtle bg-surface p-6 shadow-sm">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-muted">
            How it works
          </h2>
          <ol className="mt-4 grid gap-4 sm:grid-cols-3">
            <li className="rounded-xl border border-border-subtle bg-canvas p-4">
              <p className="text-xs font-semibold text-violet-ink">
                1. Connect GitHub
              </p>
              <p className="mt-1 text-xs text-muted">
                Authorize BugDNA and pick the exact repositories you want it to
                read.
              </p>
            </li>
            <li className="rounded-xl border border-border-subtle bg-canvas p-4">
              <p className="text-xs font-semibold text-violet-ink">
                2. Choose a repository
              </p>
              <p className="mt-1 text-xs text-muted">
                Filter your authorized repositories and pick an open pull
                request.
              </p>
            </li>
            <li className="rounded-xl border border-border-subtle bg-canvas p-4">
              <p className="text-xs font-semibold text-violet-ink">
                3. Analyze a pull request
              </p>
              <p className="mt-1 text-xs text-muted">
                Inspect findings on changed files and review comment previews
                before approving.
              </p>
            </li>
          </ol>
        </section>

        {/* Collapsed manual fallback */}
        <details className="rounded-2xl border border-border-subtle bg-surface p-6 shadow-sm">
          <summary className="cursor-pointer text-sm font-semibold text-ink focus:outline-none">
            Advanced
          </summary>

          <div className="mt-4 space-y-6 border-t border-border-subtle pt-4">
            <div className="rounded-xl border border-border-subtle bg-canvas p-4 text-xs text-muted space-y-1.5">
              <p>
                Enter your repository in{" "}
                <code className="font-mono text-ink">owner/repo</code> format
                (for example,{" "}
                <code className="font-mono text-ink">acme/backend</code>) and a{" "}
                <a
                  href="https://github.com/settings/tokens?type=beta"
                  target="_blank"
                  rel="noreferrer"
                  className="font-medium text-cyan-800 hover:underline"
                >
                  GitHub fine-grained personal access token
                </a>
                .
              </p>
              <p>
                Minimum read-only permissions:{" "}
                <strong className="text-ink">Pull requests: Read-only</strong>,{" "}
                <strong className="text-ink">Contents: Read-only</strong>,{" "}
                <strong className="text-ink">Metadata: Read-only</strong>.
              </p>
            </div>

            <form onSubmit={handleManualConnect} className="grid gap-3 sm:grid-cols-3">
              <input
                type="text"
                required
                value={manualRepo}
                onChange={(e) => setManualRepo(e.target.value)}
                placeholder="owner/repo"
                className="rounded-lg border border-border-subtle bg-canvas px-3 py-2 text-sm text-ink"
              />
              <input
                type="password"
                required
                value={manualToken}
                onChange={(e) => setManualToken(e.target.value)}
                placeholder="github_pat_..."
                className="rounded-lg border border-border-subtle bg-canvas px-3 py-2 text-sm text-ink"
              />
              <button
                type="submit"
                disabled={manualSaving || sessionExpired}
                className="rounded-lg bg-violet-700 px-4 py-2 text-sm font-semibold text-white hover:bg-violet-800 disabled:opacity-50"
              >
                {manualSaving ? "Saving..." : "Save manual connection"}
              </button>
            </form>

            {integrations.length > 0 && (
              <div className="text-xs text-muted">
                Manually saved repositories:{" "}
                {integrations.map((item) => item.repo_full_name).join(", ")}
              </div>
            )}

            <form onSubmit={handleManualAnalyze} className="space-y-3">
              <p className="text-xs font-semibold uppercase tracking-wider text-muted">
                Manual PR snapshot check
              </p>
              <div className="grid gap-3 sm:grid-cols-4">
                <input
                  type="text"
                  required
                  value={snapshotRepo}
                  onChange={(e) => setSnapshotRepo(e.target.value)}
                  placeholder="owner/repo"
                  className="rounded-lg border border-border-subtle bg-canvas px-3 py-2 text-sm text-ink"
                />
                <input
                  type="number"
                  min={1}
                  required
                  value={snapshotPR}
                  onChange={(e) => setSnapshotPR(Number(e.target.value))}
                  placeholder="PR #"
                  className="rounded-lg border border-border-subtle bg-canvas px-3 py-2 text-sm text-ink"
                />
                <input
                  type="text"
                  value={snapshotSha}
                  onChange={(e) => setSnapshotSha(e.target.value)}
                  placeholder="commit sha"
                  className="rounded-lg border border-border-subtle bg-canvas px-3 py-2 text-sm text-ink"
                />
                <input
                  type="text"
                  required
                  value={snapshotPath}
                  onChange={(e) => setSnapshotPath(e.target.value)}
                  placeholder="path/to/file.py"
                  className="rounded-lg border border-border-subtle bg-canvas px-3 py-2 text-sm text-ink"
                />
              </div>
              <textarea
                rows={4}
                value={snapshotCode}
                onChange={(e) => setSnapshotCode(e.target.value)}
                className="w-full rounded-lg border border-border-subtle bg-canvas p-3 font-mono text-xs text-ink"
              />
              <button
                type="submit"
                disabled={analyzingPR || sessionExpired}
                className="rounded-lg border border-border-subtle bg-canvas px-4 py-2 text-xs font-semibold text-ink hover:bg-surface-muted disabled:opacity-50"
              >
                Analyze snapshot
              </button>
            </form>

            {reviews.length > 0 && (
              <div className="text-xs text-muted">
                Recent PR analyses: {reviews.length}
              </div>
            )}
          </div>
        </details>
      </div>
    </main>
  );
}

export default function GitHubPage() {
  return (
    <Suspense
      fallback={
        <main className="min-h-screen bg-canvas px-6 py-10 text-sm text-muted">
          Loading GitHub PR Guardian...
        </main>
      }
    >
      <GitHubOnboardingContent />
    </Suspense>
  );
}
