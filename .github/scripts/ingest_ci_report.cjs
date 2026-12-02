const MAX_REPORT_BYTES = 2 * 1024 * 1024;
const MAX_RESPONSE_BYTES = 64 * 1024;

async function ingestCIReport({ apiUrl, token, report, publicationStatus, fetchImpl = fetch }) {
  const apiBase = String(apiUrl || "").trim().replace(/\/+$/, "");
  const credential = String(token || "");
  if (!apiBase && !credential) return { status: "not_configured" };
  if (Boolean(apiBase) !== Boolean(credential)) {
    return { status: "failed", reason: "configure both BUGDNA_API_URL and BUGDNA_INGEST_TOKEN" };
  }
  if (publicationStatus !== "published") {
    return { status: "skipped", reason: "report has not been published to the pull request" };
  }

  try {
    const parsed = new URL(apiBase);
    if ((parsed.protocol !== "https:" && !["localhost", "127.0.0.1"].includes(parsed.hostname)) || parsed.username || parsed.password || parsed.search || parsed.hash) {
      return { status: "failed", reason: "API URL must use HTTPS without embedded credentials, query, or fragment" };
    }
    const endpoint = apiBase.endsWith("/api/v1")
      ? `${apiBase}/reviews/ingest`
      : `${apiBase}/api/v1/reviews/ingest`;
    const body = JSON.stringify(report);
    if (Buffer.byteLength(body, "utf8") > MAX_REPORT_BYTES) {
      return { status: "failed", reason: "report exceeds the 2 MiB ingestion limit" };
    }
    const response = await fetchImpl(endpoint, {
      method: "POST",
      redirect: "error",
      signal: AbortSignal.timeout(10000),
      headers: {
        Authorization: `Bearer ${credential}`,
        "Content-Type": "application/json",
        "X-BugDNA-Publication-Status": "published",
      },
      body,
    });
    if (!response.ok) {
      return { status: "failed", reason: `backend returned HTTP ${response.status}` };
    }
    const responseText = await response.text();
    if (Buffer.byteLength(responseText, "utf8") > MAX_RESPONSE_BYTES) {
      return { status: "failed", reason: "backend response exceeded 64 KiB" };
    }
    const result = JSON.parse(responseText);
    if (typeof result.review?.id !== "string" || typeof result.duplicate !== "boolean") {
      return { status: "failed", reason: "backend returned an invalid ingestion response" };
    }
    return {
      status: result.duplicate ? "duplicate" : "uploaded",
      reviewId: result.review.id,
    };
  } catch (error) {
    return {
      status: "failed",
      reason: `request failed (${error?.name || "Error"})`,
    };
  }
}

module.exports = { ingestCIReport };
