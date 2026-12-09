import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../lib/api.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
});
const { api } = await import("data:text/javascript;base64," + Buffer.from(outputText).toString("base64"));

test("project scans require a session before transport", async () => {
  await assert.rejects(api.scanProject("p1"), /Authentication required/);
});

test("saving a scan submits a project ID and the active bearer token", async (t) => {
  globalThis.window = {localStorage: {getItem: () => "fixture"}};
  t.after(() => { delete globalThis.window; });
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.ok(url.endsWith("/api/v1/scans"));
    assert.equal(options.headers.get("authorization"), "Bearer fixture");
    assert.equal(options.method, "POST");
    assert.deepEqual(JSON.parse(options.body), {project_id: "p1"});
    return Response.json({id: "fixture-scan"});
  });
  assert.deepEqual(await api.scanProject("p1"), {id: "fixture-scan"});
});

test("local scanner reports server validation failures to the caller", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    Response.json({detail: "Project directory is outside configured roots"}, {status: 403}));
  await assert.rejects(api.runLocalScan("/fixture"), /outside configured roots/);
});

test("project review history and one-time CI token use the authenticated client", async (t) => {
  globalThis.window = {localStorage: {getItem: () => "owner-session"}};
  t.after(() => { delete globalThis.window; });
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(options.headers.get("authorization"), "Bearer owner-session");
    if (String(url).includes("ci-review-token")) {
      assert.equal(options.method, "POST");
      return Response.json({project_id: "p1", token: "one-time-token", created_at: "2026-12-02T00:00:00Z"});
    }
    assert.ok(String(url).includes("/api/v1/projects/p1/reviews?limit=20&offset=0"));
    return Response.json([]);
  });
  assert.equal((await api.projectReviewToken("p1")).token, "one-time-token");
  assert.deepEqual(await api.projectReviews("p1"), []);
});

test("dashboardFindings passes severity and pagination parameters with auth", async (t) => {
  globalThis.window = {localStorage: {getItem: () => "owner-session"}};
  t.after(() => { delete globalThis.window; });
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(options.headers.get("authorization"), "Bearer owner-session");
    assert.ok(String(url).includes("/api/v1/dashboard/findings?severity=critical%2Chigh&limit=25&offset=25"));
    return Response.json({total: 30, limit: 25, offset: 25, items: []});
  });
  const res = await api.dashboardFindings({severity: "critical,high", limit: 25, offset: 25});
  assert.equal(res.total, 30);
});

test("scanSnippet posts Python code to /api/v1/scanner/snippet", async (t) => {
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.ok(String(url).endsWith("/api/v1/scanner/snippet"));
    assert.equal(options.method, "POST");
    assert.deepEqual(JSON.parse(options.body), {
      filename: "collect.py",
      code: "def collect(item, items=[]):\n    return items",
    });
    return Response.json({scan_id: "s1", status: "completed", files: [], errors: []});
  });
  const res = await api.scanSnippet("def collect(item, items=[]):\n    return items");
  assert.equal(res.status, "completed");
});

test("forgotPassword returns cooldown and surfaces 503 service outages", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    Response.json({message: "If an account exists for this email, you’ll receive a password reset link.", cooldown_seconds: 60}));
  const ok = await api.forgotPassword("user@example.com");
  assert.equal(ok.cooldown_seconds, 60);

  t.mock.method(globalThis, "fetch", async () =>
    Response.json({detail: "Password reset email delivery is temporarily unavailable."}, {status: 503}));
  await assert.rejects(api.forgotPassword("user@example.com"), /temporarily unavailable/);
});

test("githubConnect sends repo and token with auth", async (t) => {
  globalThis.window = {localStorage: {getItem: () => "owner-session"}};
  t.after(() => { delete globalThis.window; });
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.ok(String(url).endsWith("/api/v1/github/connect"));
    assert.equal(options.headers.get("authorization"), "Bearer owner-session");
    return Response.json({id: "g1", repo_full_name: "octocat/buggy-py", created_at: "2026-12-07T00:00:00Z"});
  });
  const res = await api.githubConnect("octocat/buggy-py", "ghp_fixture123");
  assert.equal(res.repo_full_name, "octocat/buggy-py");
});

test("githubStartOAuth and githubAnalyzeRemotePR send authenticated requests", async (t) => {
  globalThis.window = {localStorage: {getItem: () => "owner-session"}};
  t.after(() => { delete globalThis.window; });
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(options.headers.get("authorization"), "Bearer owner-session");
    if (String(url).endsWith("/api/v1/github/oauth/start")) {
      assert.equal(options.method, "POST");
      return Response.json({authorize_url: "https://github.com/login/oauth/authorize?state=abc"});
    }
    if (String(url).endsWith("/api/v1/github/pr/analyze-remote")) {
      assert.equal(options.method, "POST");
      assert.deepEqual(JSON.parse(options.body), {
        repo_full_name: "octocat/buggy-py",
        pr_number: 12,
      });
      return Response.json({id: "rev1", comments_published: false, findings: []});
    }
    throw new Error(`Unexpected URL ${url}`);
  });

  const started = await api.githubStartOAuth();
  assert.ok(started.authorize_url.includes("github.com/login/oauth/authorize"));

  const analyzed = await api.githubAnalyzeRemotePR({
    repo_full_name: "octocat/buggy-py",
    pr_number: 12,
  });
  assert.equal(analyzed.comments_published, false);
});

test("githubStartAuthOAuth and githubExchangeAuth work without prior token", async (t) => {
  t.mock.method(globalThis, "fetch", async (url, options) => {
    if (String(url).endsWith("/api/v1/github/oauth/start-auth")) {
      assert.equal(options.method, "POST");
      assert.deepEqual(JSON.parse(options.body), {next_path: "/github"});
      return Response.json({authorize_url: "https://github.com/login/oauth/authorize?state=xyz"});
    }
    if (String(url).endsWith("/api/v1/github/oauth/exchange")) {
      assert.equal(options.method, "POST");
      assert.deepEqual(JSON.parse(options.body), {code: "ex_123"});
      return Response.json({
        access_token: "jwt_123",
        token_type: "bearer",
        user: {id: "u1", email: "gh@example.com", full_name: "GH User", is_active: true},
        next_path: "/github",
      });
    }
    throw new Error(`Unexpected URL ${url}`);
  });

  const started = await api.githubStartAuthOAuth("/github");
  assert.ok(started.authorize_url.includes("state=xyz"));

  const exchanged = await api.githubExchangeAuth("ex_123");
  assert.equal(exchanged.access_token, "jwt_123");
  assert.equal(exchanged.next_path, "/github");
});

test("authProviders and googleSignIn send expected payloads", async (t) => {
  t.mock.method(globalThis, "fetch", async (url, options) => {
    if (String(url).endsWith("/api/v1/auth/providers")) {
      return Response.json({
        github_enabled: false,
        google_enabled: true,
        google_client_id: "123.apps.googleusercontent.com",
        google_csrf_token: "csrf_abc",
        google_nonce: "nonce_xyz",
      });
    }
    if (String(url).endsWith("/api/v1/auth/google")) {
      assert.equal(options.method, "POST");
      assert.deepEqual(JSON.parse(options.body), {
        credential: "google.id.token",
        csrf_token: "csrf_abc",
      });
      return Response.json({
        access_token: "jwt_google",
        token_type: "bearer",
        user: {id: "u2", email: "g@example.com", full_name: "G User", is_active: true},
      });
    }
    throw new Error(`Unexpected URL ${url}`);
  });

  const providers = await api.authProviders();
  assert.equal(providers.google_enabled, true);
  assert.equal(providers.github_enabled, false);

  const signedIn = await api.googleSignIn("google.id.token", providers.google_csrf_token);
  assert.equal(signedIn.access_token, "jwt_google");
});

test("bugMemoryDemo and bugMemoryDemoCheck work without prior session", async (t) => {
  t.mock.method(globalThis, "fetch", async (url, options) => {
    if (String(url).endsWith("/api/v1/bug-memory/demo")) {
      return Response.json({demo_mode: true, check_run: {verdict: "regression_confirmed"}});
    }
    if (String(url).endsWith("/api/v1/bug-memory/demo/check")) {
      assert.equal(options.method, "POST");
      assert.deepEqual(JSON.parse(options.body), {candidate_key: "fixed"});
      return Response.json({demo_mode: true, check_run: {verdict: "passed"}});
    }
    throw new Error(`Unexpected URL ${url}`);
  });

  const demo = await api.bugMemoryDemo();
  assert.equal(demo.check_run.verdict, "regression_confirmed");

  const fixed = await api.bugMemoryDemoCheck("fixed");
  assert.equal(fixed.check_run.verdict, "passed");
});

test("bugMemoryDemoDraftFromReport and bugMemoryDemoFixPR call expected endpoints", async (t) => {
  t.mock.method(globalThis, "fetch", async (url, options) => {
    if (String(url).endsWith("/api/v1/bug-memory/demo/draft-from-report")) {
      assert.equal(options.method, "POST");
      return Response.json({status: "draft", needs_developer_input: true});
    }
    if (String(url).endsWith("/api/v1/bug-memory/demo/fix-pr")) {
      assert.equal(options.method, "POST");
      return Response.json({mode: "Local PR preview", published: false, tests_passed: true});
    }
    throw new Error(`Unexpected URL ${url}`);
  });

  const draft = await api.bugMemoryDemoDraftFromReport("Quantity zero blank");
  assert.equal(draft.status, "draft");

  const fixPr = await api.bugMemoryDemoFixPR();
  assert.equal(fixPr.mode, "Local PR preview");
  assert.equal(fixPr.published, false);
});
