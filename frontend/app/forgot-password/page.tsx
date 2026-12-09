"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Dna, RefreshCw } from "lucide-react";
import { api } from "@/lib/api";

const RECOVERY_EMAIL_KEY = "bugdna_recovery_email";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const [confirmation, setConfirmation] = useState("");
  const [cooldown, setCooldown] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const saved = window.sessionStorage.getItem(RECOVERY_EMAIL_KEY);
    if (saved) {
      setEmail(saved);
      window.sessionStorage.removeItem(RECOVERY_EMAIL_KEY);
    }
  }, []);

  useEffect(() => {
    if (cooldown <= 0) return;
    const timer = setInterval(() => {
      setCooldown((prev) => (prev > 1 ? prev - 1 : 0));
    }, 1000);
    return () => clearInterval(timer);
  }, [cooldown]);

  const sendReset = async () => {
    setError(null);
    setLoading(true);
    try {
      const res = await api.forgotPassword(email.trim());
      setConfirmation(
        res.message ||
          "If an account exists for this email, you’ll receive a password reset link."
      );
      setCooldown(res.cooldown_seconds ?? 60);
      setSubmitted(true);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to send reset link right now. Please retry."
      );
    } finally {
      setLoading(false);
    }
  };

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await sendReset();
  };

  return (
    <main className="flex min-h-screen items-center justify-center bg-canvas px-4">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-surface p-8 shadow-lg shadow-violet-950/5">
        <div className="mb-6 flex items-center gap-2.5">
          <Dna className="h-6 w-6 text-violet-ink" aria-hidden="true" />
          <h1 className="text-xl font-semibold">Forgot password</h1>
        </div>

        {error && (
          <div
            role="alert"
            className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#EF4444]/40 bg-[#EF4444]/10 p-3 text-sm text-red-800"
          >
            <span>{error}</span>
            <button
              type="button"
              onClick={sendReset}
              disabled={loading || cooldown > 0}
              className="inline-flex items-center gap-1 rounded border border-red-300 bg-white px-2.5 py-1 text-xs font-medium text-red-800 hover:bg-red-50 disabled:opacity-50"
            >
              <RefreshCw className="h-3 w-3" aria-hidden="true" />
              Retry
            </button>
          </div>
        )}

        {submitted ? (
          <div className="space-y-4">
            <div
              role="status"
              className="rounded-lg border border-[#22D3EE]/40 bg-[#22D3EE]/10 p-4 text-sm text-slate-900 space-y-2"
            >
              <p>{confirmation}</p>
              <p className="text-xs text-slate-700">
                Email entered:{" "}
                <span className="font-mono font-medium text-slate-900">
                  {email.trim()}
                </span>
              </p>
            </div>

            <button
              type="button"
              onClick={sendReset}
              disabled={loading || cooldown > 0}
              className="w-full rounded-lg bg-violet-700 py-2.5 text-sm font-medium text-white hover:bg-violet-800 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {loading
                ? "Sending..."
                : cooldown > 0
                ? `Resend reset email (${cooldown}s)`
                : "Resend reset email"}
            </button>

            <div className="flex items-center justify-between gap-3 pt-1 text-sm">
              <button
                type="button"
                onClick={() => {
                  setSubmitted(false);
                  setError(null);
                }}
                className="font-medium text-violet-800 hover:underline"
              >
                Change email
              </button>
              <Link href="/login" className="text-cyan-800 hover:underline">
                Back to sign in
              </Link>
            </div>
          </div>
        ) : (
          <form onSubmit={onSubmit} className="space-y-4">
            <div>
              <label
                htmlFor="recovery-email"
                className="mb-1.5 block text-sm text-slate-700"
              >
                Email
              </label>
              <input
                id="recovery-email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                className="w-full rounded-lg border border-slate-300 bg-canvas px-3.5 py-2.5 text-sm text-slate-900 focus:border-[#7C5CFC] focus:outline-none"
              />
            </div>
            <button
              type="submit"
              disabled={loading}
              className="w-full rounded-lg bg-violet-700 py-2.5 text-sm font-medium text-white hover:bg-violet-800 disabled:opacity-60"
            >
              {loading ? "Sending..." : "Send reset link"}
            </button>
          </form>
        )}

        {!submitted && (
          <p className="mt-5 text-center text-sm text-slate-600">
            <Link href="/login" className="text-cyan-800 hover:underline">
              Back to sign in
            </Link>
          </p>
        )}
      </div>
    </main>
  );
}
