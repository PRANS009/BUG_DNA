"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Dna } from "lucide-react";
import { GoogleSignInButton } from "@/components/GoogleSignInButton";
import { api, setStoredToken } from "@/lib/api";

const GITHUB_LOGIN_MESSAGES: Record<string, string> = {
  cancelled: "GitHub sign-in was cancelled.",
  pending_approval:
    "Your organization admin must approve the BugDNA App installation before signing in.",
  link_required:
    "An account with this email already exists. Sign in once with your email and password below to link GitHub securely.",
  invalid_state: "GitHub sign-in expired. Please try again.",
  error: "GitHub sign-in could not be completed. Please try again.",
};

function LoginContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextParam = searchParams.get("next") ?? "";
  const safeNext =
    nextParam.startsWith("/") && !nextParam.startsWith("//")
      ? nextParam
      : "/dashboard";
  const githubExchange = searchParams.get("github_exchange") ?? "";
  const githubStatus = searchParams.get("github_status") ?? "";

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [githubLoading, setGithubLoading] = useState(Boolean(githubExchange));
  const [githubEnabled, setGithubEnabled] = useState(false);
  const [googleClientId, setGoogleClientId] = useState<string | null>(
    process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID || null
  );
  const [googleCsrf, setGoogleCsrf] = useState("");
  const [googleNonce, setGoogleNonce] = useState("");
  const [pendingGoogleCredential, setPendingGoogleCredential] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api
      .authProviders()
      .then((p) => {
        if (!active) return;
        setGithubEnabled(p.github_enabled);
        if (p.google_client_id) {
          setGoogleClientId(p.google_client_id);
        }
        setGoogleCsrf(p.google_csrf_token);
        setGoogleNonce(p.google_nonce);
      })
      .catch(() => {
        // Keep email login usable if provider discovery fails
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!githubExchange) return;
    let cancelled = false;
    setGithubLoading(true);
    setError(null);
    api
      .githubExchangeAuth(githubExchange)
      .then((res) => {
        if (cancelled) return;
        setStoredToken(res.access_token);
        router.replace(res.next_path || "/dashboard");
      })
      .catch((err) => {
        if (cancelled) return;
        setError(
          err instanceof Error ? err.message : "GitHub sign-in failed."
        );
        setGithubLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [githubExchange, router]);

  const onContinueWithGitHub = async () => {
    setError(null);
    setGithubLoading(true);
    try {
      const { authorize_url } = await api.githubStartAuthOAuth(safeNext);
      window.location.assign(authorize_url);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "GitHub sign-in is currently unavailable."
      );
      setGithubLoading(false);
    }
  };

  const onGoogleCredential = async (credential: string) => {
    setError(null);
    setNotice(null);
    setLoading(true);
    try {
      const res = await api.googleSignIn(credential, googleCsrf);
      setStoredToken(res.access_token);
      router.push(safeNext);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Google sign-in failed.";
      if (/already exists/i.test(msg)) {
        setPendingGoogleCredential(credential);
        setNotice(
          "An account with this email already exists. Sign in once with your password below to link Google."
        );
      } else {
        setError(msg);
      }
    } finally {
      setLoading(false);
    }
  };

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await api.login(email, password);
      setStoredToken(res.access_token);
      if (pendingGoogleCredential && googleCsrf) {
        try {
          await api.googleLink(pendingGoogleCredential, googleCsrf);
        } catch {
          // Proceed with authenticated session even if linking is skipped
        }
      }
      if (githubStatus === "link_required") {
        router.push("/github");
      } else {
        router.push(safeNext);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setLoading(false);
    }
  };

  const githubNotice = githubStatus ? GITHUB_LOGIN_MESSAGES[githubStatus] : null;
  const googleAvailable = Boolean(googleClientId && googleCsrf && googleNonce);

  return (
    <main className="flex min-h-screen items-center justify-center bg-canvas px-4">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-surface p-8 shadow-lg shadow-violet-950/5">
        <div className="mb-6 flex items-center gap-2.5">
          <Dna className="h-6 w-6 text-violet-ink" />
          <h1 className="text-xl font-semibold">Sign in to BugDNA AI</h1>
        </div>
        {(githubNotice || notice) && (
          <div
            role="status"
            className="mb-4 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950"
          >
            {notice || githubNotice}
          </div>
        )}
        {error && (
          <div className="mb-4 rounded-lg border border-[#EF4444]/40 bg-[#EF4444]/10 p-3 text-sm text-red-800">
            {error}
          </div>
        )}
        <div className="space-y-3">
          {googleAvailable && googleClientId && (
            <GoogleSignInButton
              clientId={googleClientId}
              nonce={googleNonce}
              onCredential={onGoogleCredential}
            />
          )}
          <button
            type="button"
            onClick={onContinueWithGitHub}
            disabled={!githubEnabled || githubLoading || loading}
            className="flex w-full items-center justify-center gap-2 rounded-lg border border-slate-300 bg-canvas py-2.5 text-sm font-medium text-slate-900 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-55 focus:outline-none focus:ring-2 focus:ring-[#7C5CFC]"
          >
            <svg aria-hidden="true" viewBox="0 0 16 16" className="h-4 w-4 fill-current">
              <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z" />
            </svg>
            {githubLoading ? "Signing in with GitHub..." : "Continue with GitHub"}
          </button>
          {!githubEnabled && (
            <p className="text-center text-xs text-slate-500">
              GitHub sign-in is currently unavailable on this server.
            </p>
          )}
        </div>
        <div className="relative my-4 flex items-center">
          <div className="flex-grow border-t border-slate-200" />
          <span className="mx-3 text-xs uppercase text-slate-400">or</span>
          <div className="flex-grow border-t border-slate-200" />
        </div>
        <form onSubmit={onSubmit} className="space-y-4">
          <div>
            <label htmlFor="email" className="mb-1.5 block text-sm text-slate-700">Email</label>
            <input
              id="email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded-lg border border-slate-300 bg-canvas px-3.5 py-2.5 text-sm text-slate-900 focus:border-[#7C5CFC] focus:outline-none"
              placeholder="you@example.com"
            />
          </div>
          <div>
            <div className="mb-1.5 flex items-center justify-between">
              <label htmlFor="password" className="block text-sm text-slate-700">Password</label>
              <Link
                href="/forgot-password"
                onClick={() => {
                  if (email.trim() && typeof window !== "undefined") {
                    window.sessionStorage.setItem("bugdna_recovery_email", email.trim());
                  }
                }}
                className="inline-block py-1 text-xs font-medium text-cyan-800 hover:underline"
              >
                Forgot password?
              </Link>
            </div>
            <input
              id="password"
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-lg border border-slate-300 bg-canvas px-3.5 py-2.5 text-sm text-slate-900 focus:border-[#7C5CFC] focus:outline-none"
            />
          </div>
          <button
            disabled={loading}
            className="w-full rounded-lg bg-violet-700 py-2.5 text-sm font-medium text-white hover:bg-violet-800 disabled:opacity-60"
          >
            {loading ? "Signing in..." : "Sign in"}
          </button>
        </form>
        <p className="mt-5 text-center text-sm text-slate-600">
          No account yet?{" "}
          <Link href="/register" className="text-cyan-800 hover:underline">
            Create one
          </Link>
        </p>
      </div>
    </main>
  );
}

export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <main className="flex min-h-screen items-center justify-center bg-canvas px-4 text-sm text-slate-600">
          Loading…
        </main>
      }
    >
      <LoginContent />
    </Suspense>
  );
}
