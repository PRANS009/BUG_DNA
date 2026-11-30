import Link from "next/link";
import { ArrowRight, Dna, ShieldCheck, Sparkles, Terminal } from "lucide-react";

export default function Home() {
  return (
    <main className="min-h-screen bg-[#0B1020] text-[#F3F5FA]">
      <div className="mx-auto flex max-w-6xl flex-col px-6 py-10">
        <header className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#7C5CFC]/20 text-[#7C5CFC]">
              <Dna className="h-5 w-5" />
            </div>
            <span className="font-mono text-base font-semibold">BugDNA AI</span>
          </div>
          <div className="flex items-center gap-3 text-sm">
            <Link href="/login" className="rounded-lg px-4 py-2 text-slate-300 hover:text-white">
              Sign in
            </Link>
            <Link
              href="/dashboard"
              className="rounded-lg bg-[#7C5CFC] px-4 py-2 font-medium text-white hover:bg-[#6D4AF5]"
            >
              Open Dashboard
            </Link>
          </div>
        </header>

        <section className="py-20">
          <p className="mb-4 inline-flex items-center gap-2 rounded-full border border-[#22D3EE]/30 bg-[#22D3EE]/10 px-3 py-1 font-mono text-xs text-[#22D3EE]">
            <Sparkles className="h-3.5 w-3.5" />
            AI-Powered Software Debugging & Code Intelligence
          </p>
          <h1 className="max-w-3xl text-5xl font-semibold tracking-tight sm:text-7xl">
            Understand Your Bugs.
            <br />
            <span className="text-[#7C5CFC]">Discover Their DNA.</span>
          </h1>
          <p className="mt-6 max-w-2xl text-lg text-slate-300">
            Scan Python repositories with AST intelligence, track recurring bug
            fingerprints across history, inspect root-cause evidence, and apply
            approval-bound patches safely.
          </p>
          <div className="mt-10 flex flex-wrap gap-4">
            <Link
              href="/scanner"
              className="inline-flex items-center gap-2 rounded-lg bg-[#7C5CFC] px-5 py-3 font-medium text-white hover:bg-[#6D4AF5]"
            >
              Launch Code Scanner
              <ArrowRight className="h-4 w-4" />
            </Link>
            <Link
              href="/register"
              className="rounded-lg border border-slate-700 bg-[#121A2B] px-5 py-3 font-medium text-slate-200 hover:border-slate-500"
            >
              Create Account
            </Link>
          </div>
        </section>

        <section className="grid gap-5 md:grid-cols-3">
          <div className="rounded-xl border border-slate-800 bg-[#121A2B] p-6">
            <Dna className="mb-3 h-6 w-6 text-[#22D3EE]" />
            <h2 className="text-base font-semibold">BugDNA Fingerprinting</h2>
            <p className="mt-2 text-sm text-slate-400">
              Deterministic SHA-256 structural identities track open, resolved, and
              reintroduced issues across scans without inflating counts.
            </p>
          </div>
          <div className="rounded-xl border border-slate-800 bg-[#121A2B] p-6">
            <ShieldCheck className="mb-3 h-6 w-6 text-[#22C55E]" />
            <h2 className="text-base font-semibold">Approval-Bound Fixes</h2>
            <p className="mt-2 text-sm text-slate-400">
              Unified diffs bound to exact file hashes prevent stale overwrites,
              validate syntax before writing, and preserve instant rollback.
            </p>
          </div>
          <div className="rounded-xl border border-slate-800 bg-[#121A2B] p-6">
            <Terminal className="mb-3 h-6 w-6 text-[#7C5CFC]" />
            <h2 className="text-base font-semibold">Offline-First & M1 Ready</h2>
            <p className="mt-2 text-sm text-slate-400">
              Full AST scanning, static rules, root-cause evidence, and dependency
              graphs work without external AI services.
            </p>
          </div>
        </section>
      </div>
    </main>
  );
}
