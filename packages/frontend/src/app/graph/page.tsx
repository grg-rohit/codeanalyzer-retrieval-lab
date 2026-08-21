"use client";

import { useCallback, useEffect, useState } from "react";
import { GraphCanvas } from "@/components/GraphCanvas";
import { NodeInspector } from "@/components/NodeInspector";
import { api, type GraphEdge, type GraphNode } from "@/lib/api";

const ENTITY_TYPES = [
  "all", "class", "function", "method", "component", "hook",
  "interface", "endpoint", "service", "repository", "file",
];

export default function GraphPage() {
  const [nodes, setNodes] = useState<GraphNode[]>([]);
  const [edges, setEdges] = useState<GraphEdge[]>([]);
  const [selected, setSelected] = useState<GraphNode | null>(null);
  const [typeFilter, setTypeFilter] = useState("all");
  const [repoFilter, setRepoFilter] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const nodeData = await api.graph.listNodes(
        repoFilter || undefined,
        typeFilter === "all" ? undefined : typeFilter,
        200
      );
      setNodes(nodeData);

      // Load edges for the same repo scope
      const relData = await api.relationships.list(repoFilter || undefined, undefined, 500);
      setEdges(
        relData.map((r) => ({
          source_id: r.source_entity,
          target_id: r.target_entity,
          relationship: r.relationship_type,
          repository_id: r.repository_id,
          confidence: r.confidence,
        }))
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load graph data");
    } finally {
      setLoading(false);
    }
  }, [repoFilter, typeFilter]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="h-full flex flex-col gap-3">
      {/* Toolbar */}
      <div className="flex items-center gap-3 flex-wrap">
        <h1 className="text-xl font-bold mr-2">Graph Explorer</h1>

        <input
          type="text"
          placeholder="Repository ID (optional)"
          value={repoFilter}
          onChange={(e) => setRepoFilter(e.target.value)}
          className="bg-gray-800 border border-gray-700 rounded px-2 py-1 text-sm w-56 focus:outline-none focus:border-brand-500"
          aria-label="Filter by repository ID"
        />

        <select
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          className="bg-gray-800 border border-gray-700 rounded px-2 py-1 text-sm focus:outline-none focus:border-brand-500"
          aria-label="Filter by entity type"
        >
          {ENTITY_TYPES.map((t) => (
            <option key={t} value={t}>
              {t === "all" ? "All types" : t}
            </option>
          ))}
        </select>

        <button
          onClick={load}
          disabled={loading}
          className="bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white text-sm rounded px-3 py-1 transition-colors"
        >
          {loading ? "Loading…" : "Refresh"}
        </button>

        <span className="text-xs text-gray-500 ml-auto">
          {nodes.length} nodes · {edges.length} edges
        </span>
      </div>

      {error && (
        <p className="text-red-400 text-sm" role="alert">
          {error}
        </p>
      )}

      {/* Canvas + inspector */}
      <div className="flex flex-1 min-h-0 rounded-xl border border-gray-800 overflow-hidden">
        <div className="flex-1 bg-gray-950">
          <GraphCanvas
            nodes={nodes}
            edges={edges}
            onNodeClick={setSelected}
            height="100%"
          />
        </div>
        <NodeInspector node={selected} onClose={() => setSelected(null)} />
      </div>
    </div>
  );
}
