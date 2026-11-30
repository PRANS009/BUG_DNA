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
