"use client";

/**
 * GraphCanvas — Cytoscape.js graph visualization component.
 *
 * Renders nodes and edges returned by GET /api/v1/graph/nodes.
 * Supports pan/zoom, click-to-inspect, and entity-type filtering.
 * Cytoscape is loaded dynamically (client-only) to avoid SSR issues.
 */

import { useEffect, useRef } from "react";
import type { GraphEdge, GraphNode } from "@/lib/api";

// Colour palette per entity type
const TYPE_COLORS: Record<string, string> = {
  class:       "#6366f1",
  function:    "#22c55e",
  method:      "#84cc16",
  component:   "#f59e0b",
  hook:        "#ec4899",
  interface:   "#8b5cf6",
  endpoint:    "#ef4444",
  service:     "#14b8a6",
  repository:  "#0ea5e9",
  file:        "#94a3b8",
  directory:   "#64748b",
  variable:    "#a78bfa",
  module:      "#fb923c",
  default:     "#64748b",
};

function nodeColor(type: string): string {
  return TYPE_COLORS[type] ?? TYPE_COLORS.default;
}

interface Props {
  nodes: GraphNode[];
  edges: GraphEdge[];
  onNodeClick?: (node: GraphNode) => void;
  height?: string;
}

export function GraphCanvas({ nodes, edges, onNodeClick, height = "100%" }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const cyRef = useRef<unknown>(null);

  useEffect(() => {
    if (!containerRef.current || nodes.length === 0) return;

    let cancelled = false;

    (async () => {
      const [{ default: Cytoscape }] = await Promise.all([
        import("cytoscape"),
      ]);

      if (cancelled || !containerRef.current) return;

      // Destroy previous instance
      if (cyRef.current) {
        (cyRef.current as { destroy: () => void }).destroy();
      }

      const cy = Cytoscape({
        container: containerRef.current,
        elements: [
          ...nodes.map((n) => ({
            data: {
              id: n.id,
              label: (n.properties["name"] as string | undefined) ?? n.entity_type,
              entity_type: n.entity_type,
              ...n.properties,
            },
          })),
          ...edges.map((e, i) => ({
            data: {
              id: `edge-${i}`,
              source: e.source_id,
              target: e.target_id,
              label: e.relationship,
            },
          })),
        ],
        style: [
          {
            selector: "node",
            style: {
              "background-color": (el: unknown) =>
                nodeColor((el as { data: (k: string) => string }).data("entity_type")),
              label: "data(label)",
              color: "#f1f5f9",
              "font-size": "11px",
              "text-valign": "bottom",
              "text-halign": "center",
              "text-margin-y": 4,
              width: 36,
              height: 36,
              "border-width": 2,
              "border-color": "#1e293b",
            },
          },
          {
            selector: "node:selected",
            style: {
              "border-width": 3,
              "border-color": "#38bdf8",
              "background-color": "#38bdf8",
            },
          },
          {
            selector: "edge",
            style: {
              width: 1.5,
              "line-color": "#334155",
              "target-arrow-color": "#334155",
              "target-arrow-shape": "triangle",
              "curve-style": "bezier",
              label: "data(label)",
              "font-size": "9px",
              color: "#64748b",
              "text-rotation": "autorotate",
            },
          },
          {
            selector: "edge:selected",
            style: { "line-color": "#38bdf8", "target-arrow-color": "#38bdf8" },
          },
        ],
        layout: { name: "cose", animate: false, padding: 40 },
        wheelSensitivity: 0.3,
      });

      cyRef.current = cy;

      cy.on("tap", "node", (evt: unknown) => {
        const nodeId = (evt as { target: { id: () => string } }).target.id();
        const hit = nodes.find((n) => n.id === nodeId);
        if (hit && onNodeClick) onNodeClick(hit);
      });
    })();

    return () => {
      cancelled = true;
    };
  }, [nodes, edges, onNodeClick]);

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      if (cyRef.current) {
        (cyRef.current as { destroy: () => void }).destroy();
      }
    };
  }, []);

  if (nodes.length === 0) {
    return (
      <div className="flex items-center justify-center h-full text-gray-600 text-sm">
        No graph data. Run{" "}
        <code className="mx-1 bg-gray-800 px-1 rounded text-xs">
          codeanalyzer graph build
        </code>{" "}
        first.
      </div>
    );
  }

  return <div ref={containerRef} style={{ width: "100%", height }} className="cy-canvas" />;
}
