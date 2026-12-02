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
