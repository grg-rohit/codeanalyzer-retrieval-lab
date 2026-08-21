"use client";

import type { GraphNode } from "@/lib/api";

interface Props {
  node: GraphNode | null;
  onClose: () => void;
}

export function NodeInspector({ node, onClose }: Props) {
  if (!node) return null;

  const props = Object.entries(node.properties).filter(
    ([k]) => !["qualified_name", "extra"].includes(k)
  );

  return (
    <aside
      className="w-72 shrink-0 bg-gray-900 border-l border-gray-800 p-4 overflow-y-auto"
      aria-label="Node inspector"
    >
      <div className="flex items-center justify-between mb-3">
        <span className="text-xs font-bold uppercase tracking-wider text-gray-400">
          {node.entity_type}
        </span>
        <button
          onClick={onClose}
          className="text-gray-500 hover:text-white text-lg leading-none"
          aria-label="Close inspector"
        >
          ×
        </button>
      </div>

      <h3 className="text-sm font-semibold text-white break-all mb-3">
        {(node.properties["name"] as string | undefined) ?? node.id}
      </h3>

      <dl className="text-xs space-y-1">
        <div className="flex gap-2">
          <dt className="text-gray-500 w-20 shrink-0">ID</dt>
          <dd className="text-gray-300 break-all">{node.id}</dd>
        </div>
        <div className="flex gap-2">
          <dt className="text-gray-500 w-20 shrink-0">Repo</dt>
          <dd className="text-gray-300 break-all">{node.repository_id}</dd>
        </div>
        <div className="flex gap-2">
          <dt className="text-gray-500 w-20 shrink-0">Branch</dt>
          <dd className="text-gray-300">{node.branch}</dd>
        </div>
        <div className="flex gap-2">
          <dt className="text-gray-500 w-20 shrink-0">Confidence</dt>
          <dd className="text-gray-300">{node.confidence.toFixed(2)}</dd>
        </div>

        {props.map(([key, val]) => (
          <div key={key} className="flex gap-2">
            <dt className="text-gray-500 w-20 shrink-0 capitalize">{key.replace(/_/g, " ")}</dt>
            <dd className="text-gray-300 break-all">{String(val)}</dd>
          </div>
        ))}
      </dl>
    </aside>
  );
}
