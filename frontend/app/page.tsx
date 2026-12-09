import Link from "next/link";
import { ArrowRight, Dna, FileCode2, GitCompareArrows, ShieldCheck, Terminal } from "lucide-react";

const features = [
  { icon: GitCompareArrows, title: "Track recurring bugs", text: "Compare scans to see which findings are new, resolved, or back again." },
  { icon: ShieldCheck, title: "Review every fix", text: "Inspect the proposed diff and approve the exact change before it is applied." },
  { icon: Terminal, title: "Scan locally", text: "Inspect Python source and dependencies on your machine, even with AI turned off." },
];

export default function Home() {
  return (
    <main className="min-h-screen bg-canvas text-slate-900">
      <div className="mx-auto max-w-6xl px-5 sm:px-8">
        <header className="flex items-center justify-between gap-3 border-b border-slate-200 py-5">
          <Link href="/" className="flex items-center gap-2 text-base font-bold tracking-tight sm:text-lg">
            <Dna aria-hidden="true" className="h-8 w-8 rounded-lg bg-violet-100 p-1 text-violet-700" />
            BugDNA AI
          </Link>
          <nav aria-label="Account" className="flex items-center gap-3 text-sm sm:gap-5">
            <Link href="/login" className="font-medium text-slate-700 hover:text-violet-800">Sign in</Link>
            <Link href="/dashboard" className="rounded-lg border border-slate-300 bg-white px-3 py-2 font-medium hover:border-violet-400">Dashboard</Link>
          </nav>
        </header>

        <section className="grid items-center gap-10 py-12 sm:py-16 lg:grid-cols-[1.1fr_1fr] lg:gap-14 lg:py-24">
          <div>
            <h1 className="text-4xl font-semibold leading-[1.06] tracking-[-0.045em] sm:text-6xl">
              Understand Your Bugs.<br /><span className="text-violet-ink">Discover Their DNA.</span>
            </h1>
            <p className="mt-5 max-w-md text-lg leading-relaxed text-slate-600">
              Find bugs in your Python projects, see why they happen, and follow each fix from one scan to the next.
            </p>
            <div className="mt-7 flex flex-wrap items-center gap-4">
              <Link href="/scanner" className="inline-flex items-center gap-2 rounded-lg bg-violet-700 px-5 py-3 font-semibold text-white shadow-sm hover:bg-violet-800">
                Launch Code Scanner <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
              <Link href="/register" className="rounded-lg px-2 py-3 font-medium text-violet-800 hover:underline">Create account</Link>
            </div>
          </div>
          <figure className="min-w-0 overflow-hidden rounded-2xl border border-violet-200 bg-white shadow-xl shadow-violet-950/5">
            <figcaption className="flex items-center justify-between gap-2 border-b border-slate-200 px-5 py-4 text-sm">
              <span className="flex items-center gap-2 font-semibold"><FileCode2 aria-hidden="true" className="h-4 w-4 text-violet-700" />Example finding</span>
              <span className="font-mono text-xs text-slate-600">collect.py</span>
            </figcaption>
            <pre className="overflow-x-auto bg-violet-50/70 px-5 py-6 text-sm leading-7 text-slate-800"><code><span className="text-violet-800">def </span>collect(item, items=<mark className="rounded bg-amber-200 px-0.5 text-amber-950">[]</mark>):{"\n"}    items.append(item){"\n"}    return items</code></pre>
            <div className="border-t border-slate-200 px-5 py-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <p className="flex flex-wrap items-center gap-2 text-sm font-semibold"><span className="rounded bg-violet-100 px-2 py-0.5 font-mono text-xs text-violet-800">BD101</span>Mutable default argument</p>
                <Link
                  href="/scanner?example=collect"
                  className="inline-flex items-center gap-1.5 rounded-lg border border-violet-300 bg-violet-50 px-3 py-1.5 text-xs font-semibold text-violet-800 hover:bg-violet-100"
                >
                  Try this example <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Link>
              </div>
              <p className="mt-2 text-sm leading-6 text-slate-600">Calls that omit <code>items</code> share one list. Use <code>None</code> as the default and create a fresh list inside the function.</p>
            </div>
          </figure>
        </section>

        <section aria-label="Platform features" className="grid gap-4 pb-12 md:grid-cols-3">
          {features.map(({ icon: Icon, title, text }) => (
            <article key={title} className="rounded-xl border border-slate-200 bg-surface p-5">
              <Icon className="mb-4 h-5 w-5 text-violet-ink" aria-hidden="true" />
              <h2 className="font-semibold">{title}</h2>
              <p className="mt-2 text-sm leading-6 text-slate-600">{text}</p>
            </article>
          ))}
        </section>
      </div>
    </main>
  );
}
