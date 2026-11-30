"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Dna } from "lucide-react";
import { api, setStoredToken } from "@/lib/api";

export default function RegisterPage() {
  const router = useRouter();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await api.register(email, fullName, password);
      setStoredToken(res.access_token);
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="flex min-h-screen items-center justify-center bg-[#0B1020] px-4">
      <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-[#121A2B] p-8">
        <div className="mb-6 flex items-center gap-2.5">
          <Dna className="h-6 w-6 text-[#7C5CFC]" />
          <h1 className="text-xl font-semibold">Create BugDNA AI Account</h1>
        </div>
        {error && (
          <div className="mb-4 rounded-lg border border-[#EF4444]/40 bg-[#EF4444]/10 p-3 text-sm text-[#EF4444]">
            {error}
          </div>
        )}
        <form onSubmit={onSubmit} className="space-y-4">
          <div>
            <label htmlFor="text" className="mb-1.5 block text-sm text-slate-300">Full name</label>
            <input id="text" type="text"
              required
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-[#0B1020] px-3.5 py-2.5 text-sm text-white focus:border-[#7C5CFC] focus:outline-none"
              placeholder="Ada Lovelace"
            />
          </div>
          <div>
            <label htmlFor="email" className="mb-1.5 block text-sm text-slate-300">Email</label>
            <input id="email" type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-[#0B1020] px-3.5 py-2.5 text-sm text-white focus:border-[#7C5CFC] focus:outline-none"
              placeholder="ada@example.com"
            />
          </div>
          <div>
            <label className="mb-1.5 block text-sm text-slate-300">
              Password (8+ chars)
            </label>
            <input
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-[#0B1020] px-3.5 py-2.5 text-sm text-white focus:border-[#7C5CFC] focus:outline-none"
            />
          </div>
          <button
            disabled={loading}
            className="w-full rounded-lg bg-[#7C5CFC] py-2.5 text-sm font-medium text-white hover:bg-[#6D4AF5] disabled:opacity-60"
          >
            {loading ? "Creating account..." : "Create account"}
          </button>
        </form>
        <p className="mt-5 text-center text-sm text-slate-400">
          Already registered?{" "}
          <Link href="/login" className="text-[#22D3EE] hover:underline">
            Sign in
          </Link>
        </p>
      </div>
    </main>
  );
}
