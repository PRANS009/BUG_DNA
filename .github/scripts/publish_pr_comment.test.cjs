const assert = require("node:assert/strict");
const test = require("node:test");
const { MARKER, publishReviewComment } = require("./publish_pr_comment.cjs");

const HEAD = "a".repeat(40);
const BASE = "b".repeat(40);

function report(overrides = {}) {
  return {
    schema_version: "bugdna.pr-review.v1",
    repository: "agency/orders",
    pull_request_number: 42,
    status: "completed",
    base: { sha: BASE },
    head: { sha: HEAD },
    summary: {
      new: 1,
      pre_existing: 2,
      fixed_by_pr: 0,
      needs_review: 0,
      fixed_since_previous_review: 1,
    },
    coverage: { head: { errors: [] } },
    findings: [
      {
        state: "new",
        path: "orders.py",
        line: 24,
        rule_id: "BD101",
        title: "Mutable default argument",
        severity: "medium",
        recommendation: "Use a fresh default value.",
      },
    ],
    ...overrides,
  };
}

function pullRequest(overrides = {}) {
  return {
    state: "open",
    base: { repo: { full_name: "agency/orders" } },
    head: { sha: HEAD, repo: { full_name: "agency/orders" } },
    ...overrides,
  };
}

function mockGitHub(comments = []) {
  const calls = { created: [], updated: [] };
  const github = {
    paginate: async () => comments,
    rest: {
      issues: {
        listComments: async () => ({ data: comments }),
        updateComment: async (args) => {
          calls.updated.push(args);
          return { data: { id: args.comment_id } };
        },
        createComment: async (args) => {
          calls.created.push(args);
          return { data: { id: 101 } };
        },
      },
    },
  };
  return { github, calls };
}

test("first review creates one publisher-owned persistent comment", async () => {
  const { github, calls } = mockGitHub();
  const result = await publishReviewComment({
    github,
    owner: "agency",
    repo: "orders",
    number: 42,
    report: report(),
    getLatestPullRequest: async () => pullRequest(),
  });
  assert.deepEqual(result, { status: "published", operation: "created", comment_id: 101 });
  assert.equal(calls.created.length, 1);
  assert.match(calls.created[0].body, new RegExp(MARKER));
  assert.match(calls.created[0].body, /Fixed since previous review/);
});

test("subsequent review updates only a comment owned by github-actions bot", async () => {
  const existing = [
    { id: 1, user: { login: "reviewer", type: "User" }, body: MARKER },
    { id: 2, user: { login: "github-actions[bot]", type: "Bot" }, body: MARKER },
  ];
  const { github, calls } = mockGitHub(existing);
  const result = await publishReviewComment({
    github,
    owner: "agency",
    repo: "orders",
    number: 42,
    report: report(),
    getLatestPullRequest: async () => pullRequest(),
  });
  assert.deepEqual(result, { status: "published", operation: "updated", comment_id: 2 });
  assert.deepEqual(calls.updated.map((item) => item.comment_id), [2]);
  assert.equal(calls.created.length, 0);
});

test("stale review run cannot overwrite the latest head", async () => {
  const { github, calls } = mockGitHub();
  let reads = 0;
  const result = await publishReviewComment({
    github,
    owner: "agency",
    repo: "orders",
    number: 42,
    report: report(),
    getLatestPullRequest: async () => {
      reads += 1;
      return reads === 1
        ? pullRequest()
        : pullRequest({ head: { sha: "c".repeat(40), repo: { full_name: "agency/orders" } } });
    },
  });
  assert.equal(result.status, "skipped");
  assert.equal(calls.created.length + calls.updated.length, 0);
});

test("fork publication is skipped and untrusted markdown text is neutralized", async () => {
  const { github, calls } = mockGitHub();
  const fork = pullRequest({ head: { sha: HEAD, repo: { full_name: "contributor/orders" } } });
  const skipped = await publishReviewComment({
    github,
    owner: "agency",
    repo: "orders",
    number: 42,
    report: report(),
    getLatestPullRequest: async () => fork,
  });
  assert.equal(skipped.status, "skipped");

  const safe = await publishReviewComment({
    github,
    owner: "agency",
    repo: "orders",
    number: 42,
    report: report({ findings: [{ ...report().findings[0], path: "x\n@everyone`" }] }),
    getLatestPullRequest: async () => pullRequest(),
  });
  assert.equal(safe.status, "published");
  assert.match(calls.created[0].body, /@\u200beveryone/);
  assert.doesNotMatch(calls.created[0].body, /\n@everyone/);
  assert.doesNotMatch(calls.created[0].body, /`x\n/);
});
