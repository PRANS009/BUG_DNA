import type {
  AuthResponse,
  CIReviewToken,
  DashboardFindingsPage,
  DashboardSummary,
  DependencyGraphReport,
  FixProposal,
  Project,
  PullRequestReview,
  RegressionTestProposal,
  RootCauseExplanation,
  ScanReport,
  SavedFinding,
  SavedScan,
  User,
  ScanComparison,
  TriageRecord,
  TriageStatus,
} from "@/types/bugdna";

export const BACKEND_URL =
  process.env.NEXT_PUBLIC_BACKEND_URL || "http://127.0.0.1:8000";

const TOKEN_KEY = "bugdna_token";

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) {
    window.localStorage.setItem(TOKEN_KEY, token);
  } else {
    window.localStorage.removeItem(TOKEN_KEY);
  }
}

async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
  requireAuth = false
): Promise<T> {
  const headers = new Headers(options.headers);
  if (!headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }
  const token = getStoredToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  } else if (requireAuth) {
    throw new Error("Authentication required");
  }
  const res = await fetch(`${BACKEND_URL}${path}`, { ...options, headers });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      if (data?.detail) detail = String(data.detail);
    } catch {
      // ignore non-JSON errors
    }
    throw new Error(detail);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  health: () => apiFetch<{ status: string }>("/health"),
  scannerHealth: () =>
    apiFetch<{ status: string; engine: string }>("/api/v1/scanner/health"),

  register: (email: string, full_name: string, password: string) =>
    apiFetch<AuthResponse>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, full_name, password }),
    }),

  login: (email: string, password: string) =>
    apiFetch<AuthResponse>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),

  authProviders: () =>
    apiFetch<{
      github_enabled: boolean;
      google_enabled: boolean;
      google_client_id: string | null;
      google_csrf_token: string;
      google_nonce: string;
    }>("/api/v1/auth/providers"),

  googleSignIn: (credential: string, csrf_token: string) =>
    apiFetch<AuthResponse>("/api/v1/auth/google", {
      method: "POST",
      body: JSON.stringify({ credential, csrf_token }),
    }),

  googleLink: (credential: string, csrf_token: string) =>
    apiFetch<{ linked: boolean; email: string }>(
      "/api/v1/auth/google/link",
      {
        method: "POST",
        body: JSON.stringify({ credential, csrf_token }),
      },
      true
    ),

  forgotPassword: (email: string) =>
    apiFetch<{ message: string; cooldown_seconds?: number }>(
      "/api/v1/auth/forgot-password",
      {
        method: "POST",
        body: JSON.stringify({ email }),
      }
    ),

  resetPassword: (token: string, new_password: string) =>
    apiFetch<{ message: string }>("/api/v1/auth/reset-password", {
      method: "POST",
      body: JSON.stringify({ token, new_password }),
    }),

  logout: () => apiFetch<{ status: string }>("/api/v1/auth/logout", { method: "POST" }, true),

  me: () => apiFetch<User>("/api/v1/auth/me", {}, true),

  dashboardSummary: () =>
    apiFetch<DashboardSummary>("/api/v1/dashboard/summary", {}, true),
  dashboardFindings: (
    params: {
      severity?: string;
      project_id?: string;
      limit?: number;
      offset?: number;
    } = {}
  ) => {
    const q = new URLSearchParams();
    if (params.severity) q.set("severity", params.severity);
    if (params.project_id) q.set("project_id", params.project_id);
    if (params.limit) q.set("limit", String(params.limit));
    if (params.offset) q.set("offset", String(params.offset));
    const qs = q.toString();
    return apiFetch<DashboardFindingsPage>(
      `/api/v1/dashboard/findings${qs ? `?${qs}` : ""}`,
      {},
      true
    );
  },

  project: (id: string) => apiFetch<Project>(`/api/v1/projects/${id}`, {}, true),
  projectReviews: (id: string, limit = 20, offset = 0) =>
    apiFetch<PullRequestReview[]>(`/api/v1/projects/${id}/reviews?limit=${limit}&offset=${offset}`, {}, true),
  projectReviewToken: (id: string) =>
    apiFetch<CIReviewToken>(`/api/v1/projects/${id}/ci-review-token`, { method: "POST" }, true),
  revokeProjectReviewToken: (id: string) =>
    apiFetch<void>(`/api/v1/projects/${id}/ci-review-token`, { method: "DELETE" }, true),
  projectReview: (projectId: string, reviewId: string) =>
    apiFetch<PullRequestReview>(`/api/v1/projects/${projectId}/reviews/${reviewId}`, {}, true),
  projectScans: (id: string) => apiFetch<SavedScan[]>(`/api/v1/projects/${id}/scans`, {}, true),
  compareScans: (projectId: string, baselineId: string, currentId: string, filters: { state?: string; severity?: string; path?: string; offset?: number } = {}) => {
    const q = new URLSearchParams({ baseline_scan_id: baselineId, current_scan_id: currentId });
    if (filters.state) q.set("state", filters.state);
    if (filters.severity) q.set("severity", filters.severity);
    if (filters.path) q.set("path", filters.path);
    if (filters.offset) q.set("offset", String(filters.offset));
    return apiFetch<ScanComparison>(`/api/v1/projects/${projectId}/comparison?${q}`, {}, true);
  },
  getTriage: (findingId: string) => apiFetch<TriageRecord>(`/api/v1/findings/${findingId}/triage`, {}, true),
  updateTriage: (findingId: string, status: TriageStatus, note: string) =>
    apiFetch<TriageRecord>(`/api/v1/findings/${findingId}/triage`, {
      method: "PATCH", body: JSON.stringify({ status, note: note || null }),
    }, true),
  scanProject: (id: string) => apiFetch<SavedScan>("/api/v1/scans", {
    method: "POST", body: JSON.stringify({ project_id: id }),
  }, true),
  savedFindings: (scanId: string, offset: number) =>
    apiFetch<SavedFinding[]>(`/api/v1/scans/${scanId}/findings?offset=${offset}&limit=25`, {}, true),
  getSavedFinding: (findingId: string) =>
    apiFetch<SavedFinding>(`/api/v1/findings/${findingId}`, {}, true),
  explainSavedFinding: (findingId: string) =>
    apiFetch<RootCauseExplanation>(`/api/v1/findings/${findingId}/explain`, { method: "POST" }, true),
  listProjects: () => apiFetch<Project[]>("/api/v1/projects", {}, true),
  createProject: (payload: {
    name: string;
    description: string;
    local_path?: string;
    repo_url?: string;
  }) =>
    apiFetch<Project>(
      "/api/v1/projects",
      { method: "POST", body: JSON.stringify(payload) },
      true
    ),
  deleteProject: (id: string) =>
    apiFetch<void>(`/api/v1/projects/${id}`, { method: "DELETE" }, true),

  runLocalScan: (project_path: string) =>
    apiFetch<ScanReport>("/api/v1/scanner/scan", {
      method: "POST",
      body: JSON.stringify({ project_path }),
    }),
  scanSnippet: (code: string, filename = "collect.py") =>
    apiFetch<ScanReport>("/api/v1/scanner/snippet", {
      method: "POST",
      body: JSON.stringify({ filename, code }),
    }),
  getScanReport: (scanId: string) =>
    apiFetch<ScanReport>(`/api/v1/scanner/scan/${scanId}`),

  explainFinding: (scanId: string, findingId: string) =>
    apiFetch<RootCauseExplanation>(
      `/api/v1/scanner/scan/${scanId}/findings/${findingId}/explain`,
      { method: "POST" }
    ),

  assistFinding: (scanId: string, findingId: string, question: string) =>
    apiFetch<{ status: string; hypothesis: Record<string, string> | null }>(
      `/api/v1/scanner/scan/${scanId}/findings/${findingId}/assist`,
      { method: "POST", body: JSON.stringify({ question }) }
    ),

  generateFix: (scanId: string, findingId: string) =>
    apiFetch<FixProposal>(
      `/api/v1/scanner/scan/${scanId}/findings/${findingId}/fix`,
      { method: "POST" }
    ),
  approveFix: (fixId: string, diff_hash: string) =>
    apiFetch<FixProposal>(`/api/v1/fixes/${fixId}/approve`, {
      method: "POST",
      body: JSON.stringify({ diff_hash }),
    }),
  rejectFix: (fixId: string) =>
    apiFetch<FixProposal>(`/api/v1/fixes/${fixId}/reject`, { method: "POST" }),
  applyFix: (fixId: string) =>
    apiFetch<FixProposal>(`/api/v1/fixes/${fixId}/apply`, { method: "POST" }),
  rollbackFix: (fixId: string) =>
    apiFetch<FixProposal>(`/api/v1/fixes/${fixId}/rollback`, { method: "POST" }),

  generateTest: (scanId: string, findingId: string) =>
    apiFetch<RegressionTestProposal>(
      `/api/v1/scanner/scan/${scanId}/findings/${findingId}/tests`,
      { method: "POST" }
    ),
  approveTest: (testId: string) =>
    apiFetch<RegressionTestProposal>(`/api/v1/tests/${testId}/approve`, {
      method: "POST",
    }),
  executeTest: (testId: string) =>
    apiFetch<RegressionTestProposal>(`/api/v1/tests/${testId}/execute`, {
      method: "POST",
    }),

  getDependencies: (scanId: string, targetFile?: string) => {
    const q = targetFile ? `?target_file=${encodeURIComponent(targetFile)}` : "";
    return apiFetch<DependencyGraphReport>(
      `/api/v1/scanner/scan/${scanId}/dependencies${q}`
    );
  },

  githubStatus: () =>
    apiFetch<{
      webhook_configured: boolean;
      app_configured: boolean;
      app_slug: string | null;
      manage_access_url: string | null;
    }>("/api/v1/github/status"),
  githubStartOAuth: () =>
    apiFetch<{ authorize_url: string }>(
      "/api/v1/github/oauth/start",
      { method: "POST" },
      true
    ),
  githubStartAuthOAuth: (nextPath?: string) =>
    apiFetch<{ authorize_url: string }>("/api/v1/github/oauth/start-auth", {
      method: "POST",
      body: JSON.stringify(nextPath ? { next_path: nextPath } : {}),
    }),
  githubExchangeAuth: (code: string) =>
    apiFetch<AuthResponse & { next_path: string }>(
      "/api/v1/github/oauth/exchange",
      {
        method: "POST",
        body: JSON.stringify({ code }),
      }
    ),
  githubAccount: () =>
    apiFetch<{
      connected: boolean;
      github_username: string | null;
      installation_id: string | null;
      manage_access_url: string | null;
    }>("/api/v1/github/account", {}, true),
  githubDisconnect: () =>
    apiFetch<{ connected: boolean }>(
      "/api/v1/github/account",
      { method: "DELETE" },
      true
    ),
  githubAppRepositories: () =>
    apiFetch<
      Array<{
        id: string;
        name: string;
        owner: string;
        full_name: string;
        private: boolean;
        html_url: string;
        default_branch: string;
        via_installation: boolean;
      }>
    >("/api/v1/github/app/repositories", {}, true),
  githubRepoPulls: (owner: string, repo: string) =>
    apiFetch<
      Array<{
        number: number;
        title: string;
        head_sha: string;
        html_url: string;
        author: string;
      }>
    >(
      `/api/v1/github/repos/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/pulls`,
      {},
      true
    ),
  githubAnalyzeRemotePR: (payload: { repo_full_name: string; pr_number: number }) =>
    apiFetch<Record<string, unknown>>(
      "/api/v1/github/pr/analyze-remote",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      true
    ),
  githubIntegrations: () =>
    apiFetch<Array<{ id: string; repo_full_name: string; created_at: string }>>(
      "/api/v1/github/integrations",
      {},
      true
    ),
  githubConnect: (repo_full_name: string, access_token: string) =>
    apiFetch<{ id: string; repo_full_name: string; created_at: string }>(
      "/api/v1/github/connect",
      {
        method: "POST",
        body: JSON.stringify({ repo_full_name, access_token }),
      },
      true
    ),
  githubPRReviews: () =>
    apiFetch<Array<Record<string, unknown>>>("/api/v1/github/pr/reviews", {}, true),
  githubAnalyzePR: (payload: {
    repo_full_name: string;
    pr_number: number;
    commit_sha: string;
    changed_files: Array<{ path: string; content: string }>;
  }) =>
    apiFetch<Record<string, unknown>>(
      "/api/v1/github/pr/analyze",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      true
    ),
  githubPublishPR: (reviewId: string, approved: boolean) =>
    apiFetch<Record<string, unknown>>(
      `/api/v1/github/pr/${reviewId}/publish`,
      {
        method: "POST",
        body: JSON.stringify({ approved }),
      },
      true
    ),

  bugMemoryDemo: () =>
    apiFetch<Record<string, unknown>>("/api/v1/bug-memory/demo"),

  bugMemoryDemoCheck: (candidate_key: "broken" | "fixed" | "unrelated", head_sha?: string) =>
    apiFetch<Record<string, unknown>>("/api/v1/bug-memory/demo/check", {
      method: "POST",
      body: JSON.stringify(head_sha ? { candidate_key, head_sha } : { candidate_key }),
    }),

  bugMemoryDemoDraftFromReport: (report_text: string) =>
    apiFetch<Record<string, unknown>>("/api/v1/bug-memory/demo/draft-from-report", {
      method: "POST",
      body: JSON.stringify({ report_text }),
    }),

  bugMemoryDemoFixPR: () =>
    apiFetch<Record<string, unknown>>("/api/v1/bug-memory/demo/fix-pr", {
      method: "POST",
    }),

  fixAndOpenPR: (payload: {
    finding_id: string;
    project_id?: string;
    target_repo?: string;
    base_branch?: string;
    source_sha?: string;
  }) =>
    apiFetch<Record<string, unknown>>(
      "/api/v1/bug-memory/fix-and-open-pr",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      true
    ),

  bugMemories: (projectId: string) =>
    apiFetch<Array<Record<string, unknown>>>(
      `/api/v1/bug-memory/projects/${projectId}/memories`,
      {},
      true
    ),

  createBugMemory: (
    projectId: string,
    payload: {
      incident_title: string;
      original_symptom: string;
      expected_behavior: string;
      source_fix_ref?: string;
      regression_test_name: string;
      regression_test_id?: string | null;
      verify_command?: string;
    }
  ) =>
    apiFetch<Record<string, unknown>>(
      `/api/v1/bug-memory/projects/${projectId}/memories`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      true
    ),
};
