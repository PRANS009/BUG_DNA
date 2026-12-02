const MARKER = "<!-- bugdna-review:publisher:v1 -->";
const VALID_STATES = new Set(["new", "pre_existing", "fixed_by_pr", "needs_review"]);
const VALID_REPORT_STATUSES = new Set(["completed", "partial", "no_applicable_files"]);

function safeText(value, max = 300) {
  return String(value ?? "")
    .replace(/[\u0000-\u001f\u007f]/g, " ")
    .replace(/[\r\n]+/g, " ")
    .replace(/@/g, "@\u200b")
    .slice(0, max);
}

function inlineCode(value) {
  return safeText(value, 240).replace(/`/g, "ˋ");
}

function prose(value) {
  return safeText(value, 300).replace(/([\\*_{}\[\]<>])/g, "\\$1");
}

function validateReport(report, owner, repo, number, currentHead) {
  if (!report || report.schema_version !== "bugdna.pr-review.v1") {
    throw new Error("Unsupported or missing BugDNA review schema");
  }
  if (report.repository !== `${owner}/${repo}`) {
    throw new Error("The report repository does not match this pull request");
  }
  if (report.pull_request_number !== number) {
    throw new Error("The report pull request number does not match");
  }
  if (!report.head || report.head.sha !== currentHead) {
    throw new Error("The report is stale; the pull request head has changed");
  }
  if (!report.base || !/^[a-f0-9]{40,64}$/i.test(report.base.sha || "")) {
    throw new Error("The report has no valid base revision");
  }
  if (!VALID_REPORT_STATUSES.has(report.status)) {
    throw new Error("The report has an invalid analysis status");
  }
  const summary = report.summary || {};
  for (const key of ["new", "pre_existing", "fixed_by_pr", "needs_review", "fixed_since_previous_review"]) {
    if (!Number.isSafeInteger(summary[key]) || summary[key] < 0) {
      throw new Error(`The report has an invalid ${key} count`);
    }
  }
  if (!Array.isArray(report.findings) || !Array.isArray(report.coverage?.head?.errors)) {
    throw new Error("The report is missing findings or coverage data");
  }
  for (const finding of report.findings) {
    if (!VALID_STATES.has(finding.state) || typeof finding.path !== "string" || typeof finding.rule_id !== "string" || typeof finding.title !== "string") {
      throw new Error("The report contains a malformed finding");
    }
  }
}

function renderComment(report) {
  const summary = report.summary;
  const lines = [
    MARKER,
    "## BugDNA AI review",
    `**Analysis:** ${report.status} · **Base:** \`${inlineCode(report.base.sha.slice(0, 12))}\` → **Head:** \`${inlineCode(report.head.sha.slice(0, 12))}\``,
    `**New:** ${summary.new} · **Pre-existing:** ${summary.pre_existing} · **Fixed by PR:** ${summary.fixed_by_pr} · **Needs review:** ${summary.needs_review}`,
  ];
  if (summary.fixed_since_previous_review) {
    lines.push(`**Fixed since previous review:** ${summary.fixed_since_previous_review}`);
  }
  const errors = report.coverage.head.errors;
  if (errors.length) {
    lines.push("", "### Incomplete analysis");
    for (const error of errors.slice(0, 5)) {
      lines.push(`- \`${inlineCode(error.path)}\`: ${prose(error.category || "analysis error")}`);
    }
  }
  const actionable = report.findings
    .filter((item) => item.state === "new" || item.state === "needs_review")
    .sort((a, b) => {
      const order = { critical: 0, high: 1, medium: 2, low: 3, informational: 4 };
      return (order[a.severity] ?? 5) - (order[b.severity] ?? 5) || (a.line || 0) - (b.line || 0);
    })
    .slice(0, 10);
  if (actionable.length) {
    lines.push("", "### New findings and review items");
    for (const item of actionable) {
      const location = `${item.path}${item.line ? `:${item.line}` : ""}`;
      lines.push(`- **${prose(item.severity || "unknown")} · ${prose(item.rule_id)}** \`${inlineCode(location)}\` — ${prose(item.title)}. ${prose(item.recommendation || "Review the source evidence.")}`);
    }
  } else if (report.status === "no_applicable_files") {
    lines.push("", "No Python source files changed in this pull request.");
  } else {
    lines.push("", "No new findings require attention in this comparison.");
  }
  lines.push("", "Full evidence is available in the BugDNA Actions run artifact.");
  return lines.join("\n");
}

async function publishReviewComment({ github, owner, repo, number, report, getLatestPullRequest }) {
  const expectedRepository = `${owner}/${repo}`;
  const latest = await getLatestPullRequest();
  if (latest.state !== "open") return { status: "skipped", reason: "pull request is not open" };
  if (latest.base?.repo?.full_name !== expectedRepository) {
    return { status: "skipped", reason: "target repository identity did not match" };
  }
  if (latest.head?.repo?.full_name !== expectedRepository) {
    return { status: "skipped", reason: "fork pull requests use the read-only summary and artifact" };
  }
  if (report?.head?.sha !== latest.head.sha) {
    return { status: "skipped", reason: "a newer pull request head exists" };
  }
  validateReport(report, owner, repo, number, latest.head.sha);
  const body = renderComment(report);
  const comments = await github.paginate(github.rest.issues.listComments, {
    owner,
    repo,
    issue_number: number,
    per_page: 100,
  });
  const existing = comments
    .filter((comment) => comment.user?.login === "github-actions[bot]" && comment.user?.type === "Bot" && comment.body?.includes(MARKER))
    .sort((a, b) => new Date(b.updated_at || b.created_at) - new Date(a.updated_at || a.created_at))[0];

  // Recheck immediately before writing so a delayed run cannot replace a newer result.
  const beforeWrite = await getLatestPullRequest();
  if (beforeWrite.state !== "open" || beforeWrite.head?.sha !== latest.head.sha) {
    return { status: "skipped", reason: "the pull request changed while publication was being prepared" };
  }
  if (existing) {
    const updated = await github.rest.issues.updateComment({
      owner,
      repo,
      comment_id: existing.id,
      body,
    });
    return { status: "published", operation: "updated", comment_id: updated.data.id };
  }
  const created = await github.rest.issues.createComment({
    owner,
    repo,
    issue_number: number,
    body,
  });
  return { status: "published", operation: "created", comment_id: created.data.id };
}

module.exports = { MARKER, publishReviewComment, renderComment, validateReport };
