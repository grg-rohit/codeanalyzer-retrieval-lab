"use client";

import { useEffect, useState } from "react";
import { api, type BuildStats, type Repository, type ScanStats } from "@/lib/api";

type JobStatus = "idle" | "scanning" | "parsing" | "building" | "done" | "error";

interface RepoJob {
  repoId: string;
  status: JobStatus;
  scanStats?: ScanStats;
  buildStats?: BuildStats;
  error?: string;
}

export default function RepositoriesPage() {
  const [repos, setRepos] = useState<Repository[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pathInput, setPathInput] = useState("");
  const [jobs, setJobs] = useState<Record<string, RepoJob>>({});

  async function loadRepos() {
    setLoading(true);
    setError(null);
    try {
      setRepos(await api.repositories.list());
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadRepos();
  }, []);

  async function handleScanAndBuild() {
    const path = pathInput.trim();
    if (!path) return;

    const tempId = `pending-${Date.now()}`;
    setJobs((j) => ({ ...j, [tempId]: { repoId: tempId, status: "scanning" } }));

    try {
      // Step 1: scan
      const scanStats = await api.repositories.scan(path);
      const repoId = scanStats.repository_id;
      setJobs((j) => ({
        ...j,
        [tempId]: undefined as unknown as RepoJob,
        [repoId]: { repoId, status: "parsing", scanStats },
      }));

      // Step 2: parse
      await api.entities.parse(path);
      setJobs((j) => ({ ...j, [repoId]: { ...j[repoId], status: "building" } }));

      // Step 3: build graph (skipping re-scan and re-parse)
      const buildStats = await api.graph.build(path, "main", true, true);
      setJobs((j) => ({ ...j, [repoId]: { ...j[repoId], status: "done", buildStats } }));

      await loadRepos();
    } catch (e) {
      setJobs((j) => ({
        ...j,
        [tempId]: { repoId: tempId, status: "error", error: e instanceof Error ? e.message : "Failed" },
      }));
    }
  }

  const statusLabel: Record<JobStatus, string> = {
    idle: "Idle",
    scanning: "Scanning files…",
    parsing: "Parsing source…",
    building: "Building graph…",
    done: "Done",
    error: "Error",
  };

  const statusColor: Record<JobStatus, string> = {
    idle: "text-gray-500",
    scanning: "text-yellow-400",
    parsing: "text-blue-400",
    building: "text-purple-400",
    done: "text-green-400",
    error: "text-red-400",
  };

  return (
    <div className="flex flex-col gap-6 max-w-3xl">
      <h1 className="text-xl font-bold">Repositories</h1>

      {/* Add form */}
      <div className="bg-gray-900 rounded-xl border border-gray-800 p-4">
        <h2 className="text-sm font-semibold mb-3 text-gray-300">Add and scan a repository</h2>
        <div className="flex gap-2">
          <input
            type="text"
            value={pathInput}
            onChange={(e) => setPathInput(e.target.value)}
            placeholder="/path/to/your/repo"
            className="flex-1 bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm focus:outline-none focus:border-brand-500"
            aria-label="Repository path"
            onKeyDown={(e) => e.key === "Enter" && handleScanAndBuild()}
          />
          <button
            onClick={handleScanAndBuild}
            disabled={!pathInput.trim()}
            className="bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white text-sm rounded px-4 py-2 transition-colors"
          >
            Scan + Build
          </button>
        </div>
        <p className="text-xs text-gray-600 mt-2">
          Runs: scan → parse → embed → graph build
        </p>
      </div>

      {/* Active jobs */}
      {Object.values(jobs).filter(Boolean).map((job) => (
        <div
          key={job.repoId}
          className="bg-gray-900 rounded-xl border border-gray-800 p-4 text-sm"
        >
          <div className="flex items-center justify-between">
            <span className="font-medium">{job.repoId}</span>
            <span className={`font-semibold ${statusColor[job.status]}`}>
              {statusLabel[job.status]}
            </span>
          </div>
          {job.scanStats && (
            <p className="text-gray-500 mt-1 text-xs">
              Scanned {job.scanStats.total_files} files · {job.scanStats.new_files} new
            </p>
          )}
          {job.buildStats && (
            <p className="text-gray-500 mt-1 text-xs">
              {job.buildStats.nodes_upserted} nodes · {job.buildStats.edges_upserted} edges
            </p>
          )}
          {job.error && <p className="text-red-400 mt-1 text-xs">{job.error}</p>}
        </div>
      ))}

      {/* Repository list */}
      {error && <p className="text-red-400 text-sm" role="alert">{error}</p>}

      {loading ? (
        <p className="text-gray-500 text-sm">Loading repositories…</p>
      ) : repos.length === 0 ? (
        <p className="text-gray-600 text-sm">
          No repositories scanned yet. Add a path above to get started.
        </p>
      ) : (
        <ul className="flex flex-col gap-3" aria-label="Repository list">
          {repos.map((repo) => (
            <li
              key={repo.id}
              className="bg-gray-900 rounded-xl border border-gray-800 p-4"
            >
              <div className="flex items-start justify-between">
                <div>
                  <h3 className="font-semibold text-sm">{repo.name}</h3>
                  <p className="text-xs text-gray-500 mt-0.5">{repo.path}</p>
                </div>
                <span className="text-xs text-gray-600">{repo.branch}</span>
              </div>
              <div className="flex gap-4 mt-2 text-xs text-gray-600">
                <span>ID: <code className="text-gray-400">{repo.id.slice(0, 16)}…</code></span>
                {repo.scanned_at && (
                  <span>Scanned: {new Date(repo.scanned_at).toLocaleDateString()}</span>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
