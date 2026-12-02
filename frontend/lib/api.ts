import type {
  AuthResponse,
  CIReviewToken,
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

  logout: () => apiFetch<{ status: string }>("/api/v1/auth/logout", { method: "POST" }, true),

  me: () => apiFetch<User>("/api/v1/auth/me", {}, true),

  dashboardSummary: () =>
    apiFetch<DashboardSummary>("/api/v1/dashboard/summary", {}, true),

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
};
