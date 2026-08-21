"use client";

import { useRef, useState } from "react";
import { api, type SearchResult } from "@/lib/api";

const TYPE_COLORS: Record<string, string> = {
  class:      "bg-indigo-900 text-indigo-300",
  function:   "bg-green-900 text-green-300",
  method:     "bg-lime-900 text-lime-300",
  component:  "bg-amber-900 text-amber-300",
  hook:       "bg-pink-900 text-pink-300",
  interface:  "bg-purple-900 text-purple-300",
  endpoint:   "bg-red-900 text-red-300",
  file:       "bg-gray-800 text-gray-400",
};

function typeBadge(type: string): string {
  return TYPE_COLORS[type] ?? "bg-gray-800 text-gray-400";
}

export default function SearchPage() {
  const [query, setQuery] = useState("");
  const [repoId, setRepoId] = useState("");
  const [topK, setTopK] = useState(10);
  const [results, setResults] = useState<SearchResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [searched, setSearched] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  async function handleSearch(e?: React.FormEvent) {
    e?.preventDefault();
    const q = query.trim();
    if (!q) return;

    setLoading(true);
    setError(null);
    setSearched(false);

    try {
      const data = await api.search.query(q, repoId || undefined, topK);
      setResults(data);
      setSearched(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex flex-col gap-5 max-w-3xl">
      <h1 className="text-xl font-bold">Semantic Search</h1>

      {/* Search form */}
      <form onSubmit={handleSearch} className="flex flex-col gap-3">
        <div className="flex gap-2">
          <input
            ref={inputRef}
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search your codebase semantically…"
            className="flex-1 bg-gray-800 border border-gray-700 rounded-lg px-4 py-2 text-sm focus:outline-none focus:border-brand-500"
            aria-label="Search query"
          />
          <button
            type="submit"
            disabled={loading || !query.trim()}
            className="bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white text-sm rounded-lg px-4 py-2 transition-colors"
          >
            {loading ? "Searching…" : "Search"}
          </button>
        </div>

        <div className="flex gap-3 text-sm text-gray-400 items-center">
          <label className="flex items-center gap-2">
            <span className="shrink-0">Repo ID</span>
            <input
              type="text"
              value={repoId}
              onChange={(e) => setRepoId(e.target.value)}
              placeholder="(all)"
              className="bg-gray-800 border border-gray-700 rounded px-2 py-1 w-44 text-xs focus:outline-none focus:border-brand-500"
              aria-label="Repository ID filter"
            />
          </label>
          <label className="flex items-center gap-2">
            <span className="shrink-0">Top K</span>
            <select
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
              className="bg-gray-800 border border-gray-700 rounded px-2 py-1 text-xs focus:outline-none"
              aria-label="Number of results"
            >
              {[5, 10, 20, 50].map((n) => (
                <option key={n} value={n}>{n}</option>
              ))}
            </select>
          </label>
        </div>
      </form>

      {error && <p className="text-red-400 text-sm" role="alert">{error}</p>}

      {/* Results */}
      {searched && results.length === 0 && !loading && (
        <p className="text-gray-600 text-sm">
          No results found. Make sure you have run{" "}
          <code className="bg-gray-800 px-1 rounded text-xs">codeanalyzer embed</code> first.
        </p>
      )}

      {results.length > 0 && (
        <p className="text-xs text-gray-500">
          {results.length} result{results.length !== 1 ? "s" : ""}
        </p>
      )}

      <ul className="flex flex-col gap-3" aria-label="Search results">
        {results.map((r) => (
          <li
            key={r.id}
            className="bg-gray-900 rounded-xl border border-gray-800 p-4 hover:border-gray-700 transition-colors"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2 flex-wrap">
                  <span
                    className={`text-xs font-medium px-1.5 py-0.5 rounded ${typeBadge(r.entity_type)}`}
                  >
                    {r.entity_type}
                  </span>
                  <code className="text-xs text-gray-300 truncate">{r.file_path}</code>
                </div>
                <p className="text-xs text-gray-500 mt-1">
                  Lines {r.start_line}–{r.end_line}
                </p>
                {r.entity_id && (
                  <p className="text-xs text-gray-600 mt-0.5 truncate">
                    entity: <code className="text-gray-500">{r.entity_id}</code>
                  </p>
                )}
              </div>
              <span
                className="text-xs font-mono text-brand-400 shrink-0"
                title="Cosine similarity score"
              >
                {r.score.toFixed(3)}
              </span>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
