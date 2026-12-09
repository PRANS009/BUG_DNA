"use client";

import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { api, BACKEND_URL } from "@/lib/api";

export default function SettingsPage() {
  const [health, setHealth] = useState<string>("checking...");
  const [engine, setEngine] = useState<string>("checking...");

  useEffect(() => {
    api
      .health()
      .then((r) => setHealth(r.status))
      .catch(() => setHealth("unreachable"));
    api
      .scannerHealth()
      .then((r) => setEngine(`${r.status} (${r.engine})`))
      .catch(() => setEngine("unreachable"));
  }, []);

  return (
    <AppShell title="Settings" subtitle="Platform connectivity and runtime configuration">
      <div className="max-w-xl rounded-xl border border-slate-200 bg-surface p-6 space-y-4 text-sm">
        <div className="flex justify-between border-b border-slate-200 pb-3">
          <span className="text-slate-600">Backend Origin</span>
          <span className="font-mono text-cyan-800">{BACKEND_URL}</span>
        </div>
        <div className="flex justify-between border-b border-slate-200 pb-3">
          <span className="text-slate-600">API Health</span>
          <span className="font-medium capitalize">{health}</span>
        </div>
        <div className="flex justify-between">
          <span className="text-slate-600">Scanner Engine</span>
          <span className="font-medium">{engine}</span>
        </div>
      </div>
    </AppShell>
  );
}
