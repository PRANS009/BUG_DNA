"use client";

import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import Link from "next/link";
import { api } from "@/lib/api";
import type { Project } from "@/types/bugdna";
import { FolderPlus, Trash2 } from "lucide-react";

export default function ProjectsPage() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [localPath, setLocalPath] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    api
      .listProjects()
      .then(setProjects)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load"));
  };

  useEffect(() => {
    load();
  }, []);

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api.createProject({
        name,
        description,
        local_path: localPath || undefined,
      });
      setName("");
      setDescription("");
      setLocalPath("");
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Create failed");
    }
  };

  const remove = async (id: string) => {
    if (!window.confirm("Delete this project and its saved scan history?")) return;
    try {
      await api.deleteProject(id);
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    }
  };

  return (
    <AppShell
      title="Projects"
      subtitle="Manage authorized Python repositories and scan targets"
    >
      {error && (
        <div className="mb-4 rounded-lg border border-[#EF4444]/40 bg-[#EF4444]/10 p-3 text-sm text-[#EF4444]">
          {error}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={create}
          className="rounded-xl border border-slate-800 bg-[#121A2B] p-5 space-y-4"
        >
          <div className="flex items-center gap-2 text-sm font-semibold">
            <FolderPlus className="h-4 w-4 text-[#7C5CFC]" />
            Create Project
          </div>
          <input
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Project name"
            className="w-full rounded-lg border border-slate-700 bg-[#0B1020] px-3 py-2 text-sm"
          />
          <input
            value={localPath}
            onChange={(e) => setLocalPath(e.target.value)}
            placeholder="Authorized local path (optional)"
            className="w-full rounded-lg border border-slate-700 bg-[#0B1020] px-3 py-2 text-sm font-mono"
          />
          <textarea
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Description"
            rows={3}
            className="w-full rounded-lg border border-slate-700 bg-[#0B1020] px-3 py-2 text-sm"
          />
          <button className="w-full rounded-lg bg-[#7C5CFC] py-2 text-sm font-medium text-white hover:bg-[#6D4AF5]">
            Create Project
          </button>
        </form>

        <div className="lg:col-span-2 space-y-3">
          {projects.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-700 bg-[#121A2B]/50 p-8 text-center text-sm text-slate-400">
              No projects found. Create a project or sign in first.
            </div>
          ) : (
            projects.map((p) => (
              <div
                key={p.id}
                className="flex items-center justify-between rounded-xl border border-slate-800 bg-[#121A2B] p-4"
              >
                <div>
                  <Link className="font-semibold text-cyan-300 hover:underline" href={`/projects/${p.id}`}>{p.name}</Link>
                  {p.description && (
                    <p className="text-xs text-slate-400">{p.description}</p>
                  )}
                  {p.local_path && (
                    <p className="mt-1 font-mono text-xs text-[#22D3EE]">
                      {p.local_path}
                    </p>
                  )}
                </div>
                <button
                  onClick={() => remove(p.id)}
                  className="rounded-lg p-2 text-slate-400 hover:bg-slate-800 hover:text-[#EF4444]"
                  title="Delete project"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            ))
          )}
        </div>
      </div>
    </AppShell>
  );
}
