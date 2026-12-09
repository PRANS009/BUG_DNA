"use client";

import { Suspense, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Dna } from "lucide-react";
import { api } from "@/lib/api";

function ResetPasswordContent() {
  const searchParams = useSearchParams();
  const token = searchParams.get("token") ?? "";

  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [tokenInvalid, setTokenInvalid] = useState(!token);
  const [success, setSuccess] = useState(false);
  const [loading, setLoading] = useState(false);

  const mismatch =
    confirmPassword.length > 0 && newPassword !== confirmPassword;

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (newPassword !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    if (!token) {
      setTokenInvalid(true);
      return;
    }
    setLoading(true);
    try {
      await api.resetPassword(token, newPassword);
      setSuccess(true);
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Unable to reset password.";
      setError(msg);
      if (
        msg.toLowerCase().includes("invalid") ||
        msg.toLowerCase().includes("expired") ||
        msg.toLowerCase().includes("used")
      ) {
        setTokenInvalid(true);
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="flex min-h-screen items-center justify-center bg-canvas px-4">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-surface p-8 shadow-lg shadow-violet-950/5">
        <div className="mb-6 flex items-center gap-2.5">
          <Dna className="h-6 w-6 text-violet-ink" aria-hidden="true" />
          <h1 className="text-xl font-semibold">Set a new password</h1>
        </div>

        {success ? (
          <div className="space-y-4">
            <div
              role="status"
              className="rounded-lg border border-[#22C55E]/40 bg-[#22C55E]/10 p-4 text-sm text-emerald-800"
            >
              Password updated. Sign in with your new password.
            </div>
            <Link
              href="/login"
              className="block w-full rounded-lg bg-violet-700 py-2.5 text-center text-sm font-medium text-white hover:bg-violet-800"
            >
              Sign in
            </Link>
          </div>
        ) : tokenInvalid ? (
          <div className="space-y-4">
            <div
              role="alert"
              className="rounded-lg border border-[#EF4444]/40 bg-[#EF4444]/10 p-4 text-sm text-red-800"
            >
              {error ??
                "This password reset link is invalid, expired, or has already been used."}
            </div>
            <Link
              href="/forgot-password"
              className="block w-full rounded-lg bg-violet-700 py-2.5 text-center text-sm font-medium text-white hover:bg-violet-800"
            >
              Request a new link
            </Link>
          </div>
        ) : (
          <form onSubmit={onSubmit} className="space-y-4">
            {error && (
              <div
                role="alert"
                className="rounded-lg border border-[#EF4444]/40 bg-[#EF4444]/10 p-3 text-sm text-red-800"
              >
                {error}
              </div>
            )}
            <div>
              <label
                htmlFor="new-password"
                className="mb-1.5 block text-sm text-slate-700"
              >
                New password (8+ chars)
              </label>
              <input
                id="new-password"
                type="password"
                autoComplete="new-password"
                required
                minLength={8}
                maxLength={128}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                className="w-full rounded-lg border border-slate-300 bg-canvas px-3.5 py-2.5 text-sm text-slate-900 focus:border-[#7C5CFC] focus:outline-none"
              />
            </div>
            <div>
              <label
                htmlFor="confirm-password"
                className="mb-1.5 block text-sm text-slate-700"
              >
                Confirm new password
              </label>
              <input
                id="confirm-password"
                type="password"
                autoComplete="new-password"
                required
                minLength={8}
                maxLength={128}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                aria-invalid={mismatch}
                aria-describedby={mismatch ? "password-mismatch" : undefined}
                className="w-full rounded-lg border border-slate-300 bg-canvas px-3.5 py-2.5 text-sm text-slate-900 focus:border-[#7C5CFC] focus:outline-none"
              />
              {mismatch && (
                <p
                  id="password-mismatch"
                  className="mt-1.5 text-xs text-red-800"
                >
                  Passwords do not match.
                </p>
              )}
            </div>
            <button
              type="submit"
              disabled={loading || mismatch}
              className="w-full rounded-lg bg-violet-700 py-2.5 text-sm font-medium text-white hover:bg-violet-800 disabled:opacity-60"
            >
              {loading ? "Saving..." : "Save new password"}
            </button>
          </form>
        )}

        <p className="mt-5 text-center text-sm text-slate-600">
          <Link href="/login" className="text-cyan-800 hover:underline">
            Back to sign in
          </Link>
        </p>
      </div>
    </main>
  );
}

export default function ResetPasswordPage() {
  return (
    <Suspense
      fallback={
        <main className="flex min-h-screen items-center justify-center bg-canvas px-4 text-sm text-slate-600">
          Loading…
        </main>
      }
    >
      <ResetPasswordContent />
    </Suspense>
  );
}
