"use client";

import { AppShell } from "@/components/AppShell";
import { GitPullRequest, ShieldCheck } from "lucide-react";

export default function GitHubGuardianPage() {
  return (
    <AppShell
      title="GitHub PR Guardian"
      subtitle="Pull request changed-file analysis, fingerprint comparison, and approval-gated review comments"
    >
      <div className="rounded-xl border border-slate-800 bg-[#121A2B] p-6 space-y-4">
        <div className="flex items-center gap-2.5">
          <GitPullRequest className="h-5 w-5 text-[#7C5CFC]" />
          <h2 className="text-base font-semibold">PR Guardian Status</h2>
        </div>
        <p className="text-sm text-slate-300">
          Connect a GitHub repository via <code className="text-[#22D3EE]">POST /api/v1/github/connect</code> or
          configure a signed webhook at <code className="text-[#22D3EE]">POST /api/v1/github/webhook</code>.
        </p>
        <div className="rounded-lg border border-[#22C55E]/30 bg-[#22C55E]/10 p-4 text-xs text-slate-200 space-y-1">
          <p className="flex items-center gap-1.5 font-semibold text-[#22C55E]">
            <ShieldCheck className="h-4 w-4" /> Safety Guarantees
          </p>
          <p>• Webhook deliveries are HMAC-SHA256 verified and deduplicated by delivery ID.</p>
          <p>• Pull request comments are previewed first and never published without explicit approval.</p>
        </div>
      </div>
    </AppShell>
  );
}
