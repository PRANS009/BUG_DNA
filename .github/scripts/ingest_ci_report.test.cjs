const assert = require("node:assert/strict");
const test = require("node:test");
const { ingestCIReport } = require("./ingest_ci_report.cjs");

test("upload runs only after verified comment publication and needs explicit credentials", async () => {
  let calls = 0;
  const fetchImpl = async () => { calls += 1; return Response.json({}); };
  assert.deepEqual(await ingestCIReport({ apiUrl: "", token: "", report: {}, publicationStatus: "published", fetchImpl }), { status: "not_configured" });
  assert.deepEqual(await ingestCIReport({ apiUrl: "https://bugdna.example", token: "token", report: {}, publicationStatus: "preview", fetchImpl }), { status: "skipped", reason: "report has not been published to the pull request" });
  assert.equal(calls, 0);
});

test("uploads only to an HTTPS configured API and records publication state", async () => {
  let request;
  const result = await ingestCIReport({
    apiUrl: "https://bugdna.example/api/v1/",
    token: "project-secret",
    report: { schema_version: "bugdna.pr-review.v1" },
    publicationStatus: "published",
    fetchImpl: async (url, options) => {
      request = { url, options };
      return Response.json({ duplicate: false, review: { id: "review-1" } });
    },
  });
  assert.deepEqual(result, { status: "uploaded", reviewId: "review-1" });
  assert.equal(request.url, "https://bugdna.example/api/v1/reviews/ingest");
  assert.equal(request.options.headers.Authorization, "Bearer project-secret");
  assert.equal(request.options.headers["X-BugDNA-Publication-Status"], "published");
  assert.deepEqual(JSON.parse(request.options.body), { schema_version: "bugdna.pr-review.v1" });
});

test("duplicate reports and API failures are explicit and do not expose the token", async () => {
  const duplicate = await ingestCIReport({
    apiUrl: "https://bugdna.example",
    token: "never-log-this",
    report: {},
    publicationStatus: "published",
    fetchImpl: async () => Response.json({ duplicate: true, review: { id: "review-2" } }),
  });
  assert.deepEqual(duplicate, { status: "duplicate", reviewId: "review-2" });
  const failure = await ingestCIReport({
    apiUrl: "https://bugdna.example",
    token: "never-log-this",
    report: {},
    publicationStatus: "published",
    fetchImpl: async () => new Response("", { status: 503 }),
  });
  assert.equal(failure.status, "failed");
  assert.doesNotMatch(JSON.stringify(failure), /never-log-this/);
});

test("invalid endpoints and oversized reports fail before network transfer", async () => {
  let calls = 0;
  const fetchImpl = async () => { calls += 1; return Response.json({}); };
  const invalid = await ingestCIReport({ apiUrl: "http://remote.example", token: "token", report: {}, publicationStatus: "published", fetchImpl });
  const large = await ingestCIReport({ apiUrl: "https://bugdna.example", token: "token", report: { data: "x".repeat(2 * 1024 * 1024) }, publicationStatus: "published", fetchImpl });
  assert.equal(invalid.status, "failed");
  assert.equal(large.status, "failed");
  assert.equal(calls, 0);
});
