/**
 * Typed API client — covers all Phase 1-5 endpoints.
 *
 * Uses relative URLs in the browser (nginx handles /api → api:8000 routing).
 * Uses NEXT_PUBLIC_API_URL during SSR / server components.
 *
 * Source code text is NEVER sent or received — all responses contain
 * only metadata (file paths, entity names, line numbers, scores).
 */

const BASE_URL =
  typeof window !== "undefined"
    ? ""
    : (process.env.NEXT_PUBLIC_API_URL ?? "http://api:8000");

// ── Types ─────────────────────────────────────────────────────────────────────

export type RuntimeMode = "auto" | "local" | "cloud" | "hybrid";
export type ServiceStatus = "ok" | "degraded" | "unavailable" | "unknown";

export interface ServiceHealth {
  name: string;
  status: ServiceStatus;
  latency_ms: number | null;
  detail: string;
}

export interface HealthReport {
  status: ServiceStatus;
  mode: RuntimeMode;
  version: string;
  services: ServiceHealth[];
}

export interface Repository {
  id: string;
  name: string;
  path: string;
  branch: string;
  commit_hash: string;
  scanned_at: string | null;
  repository_id: string;
}

export interface FileEntity {
  id: string;
  repository_id: string;
  path: string;
  language: string | null;
  size_bytes: number;
  is_binary: number;
  is_secret: number;
  content_hash: string;
}

export interface GraphNode {
  id: string;
  entity_type: string;
  repository_id: string;
  branch: string;
  confidence: number;
  properties: Record<string, unknown>;
}

export interface GraphEdge {
  source_id: string;
  target_id: string;
  relationship: string;
  repository_id: string;
  confidence: number;
}

export interface PathResult {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface SearchResult {
  id: string;
  score: number;
  entity_type: string;
  file_path: string;
  start_line: number;
  end_line: number;
  repository_id: string;
  entity_id: string;
}

export interface ScanStats {
  repository_id: string;
  total_files: number;
  new_files: number;
  updated_files: number;
  skipped_unchanged: number;
  skipped_secret: number;
  skipped_binary: number;
  errors: number;
}

export interface ParseStats {
  repository_id: string;
  files_parsed: number;
  files_skipped_unchanged: number;
  files_skipped_secret: number;
  files_skipped_unsupported: number;
  entities_upserted: number;
  relationships_upserted: number;
  errors: number;
}

export interface BuildStats {
  repository_id: string;
  files_scanned: number;
  files_parsed: number;
  nodes_upserted: number;
  edges_upserted: number;
  errors: number;
}

export interface ChatSource {
  entity_id: string;
  entity_type: string;
  file_path: string;
  start_line: number;
  end_line: number;
  score: number;
}

export interface DiffReview {
  summary: string;
  risk_areas: string[];
  suggestions: string[];
  changed_entities: string[];
  model: string;
  usage: Record<string, number>;
}

export interface Entity {
  id: string;
  repository_id: string;
  entity_type?: string;
  name?: string;
  source_file: string | null;
  start_line: number | null;
  end_line: number | null;
  confidence: number;
}

export interface Relationship {
  id: string;
  repository_id: string;
  source_entity: string;
  target_entity: string;
  relationship_type: string;
  source_file: string | null;
  confidence: number;
}

// ── HTTP helpers ──────────────────────────────────────────────────────────────

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${BASE_URL}${path}`;
  const res = await fetch(url, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(`API ${res.status} ${res.statusText}: ${text}`);
  }
  return res.json() as Promise<T>;
}

// ── Health ────────────────────────────────────────────────────────────────────

export const api = {
  health: {
    get: () => request<HealthReport>("/health"),
  },

  // ── Repositories (Phase 1) ──────────────────────────────────────────────────
  repositories: {
    list: (limit = 100, offset = 0) =>
      request<Repository[]>(`/api/v1/repositories?limit=${limit}&offset=${offset}`),

    get: (id: string) =>
      request<Repository>(`/api/v1/repositories/${id}`),

    scan: (path: string, branch = "main", commitHash = "") =>
      request<ScanStats>("/api/v1/repositories/scan", {
        method: "POST",
        body: JSON.stringify({ path, branch, commit_hash: commitHash }),
      }),
  },

  // ── Files (Phase 1) ────────────────────────────────────────────────────────
  files: {
    list: (repo?: string, limit = 100, offset = 0) =>
      request<FileEntity[]>(
        `/api/v1/files?${repo ? `repo=${encodeURIComponent(repo)}&` : ""}limit=${limit}&offset=${offset}`
      ),

    get: (id: string) => request<FileEntity>(`/api/v1/files/${id}`),
  },

  // ── Entities (Phase 2) ────────────────────────────────────────────────────
  entities: {
    list: (type: string, repo?: string, limit = 100, offset = 0) =>
      request<Entity[]>(
        `/api/v1/entities?type=${encodeURIComponent(type)}${repo ? `&repo=${encodeURIComponent(repo)}` : ""}&limit=${limit}&offset=${offset}`
      ),

    get: (type: string, id: string) =>
      request<Entity>(`/api/v1/entities/${encodeURIComponent(type)}/${encodeURIComponent(id)}`),

    parse: (path: string, branch = "main") =>
      request<ParseStats>("/api/v1/repositories/parse", {
        method: "POST",
        body: JSON.stringify({ path, branch }),
      }),
  },

  // ── Relationships (Phase 2) ────────────────────────────────────────────────
  relationships: {
    list: (repo?: string, type?: string, limit = 100, offset = 0) =>
      request<Relationship[]>(
        `/api/v1/relationships?${repo ? `repo=${encodeURIComponent(repo)}&` : ""}${type ? `type=${encodeURIComponent(type)}&` : ""}limit=${limit}&offset=${offset}`
      ),
  },

  // ── Graph (Phase 3) ────────────────────────────────────────────────────────
  graph: {
    listNodes: (repo?: string, type?: string, limit = 100, offset = 0) =>
      request<GraphNode[]>(
        `/api/v1/graph/nodes?${repo ? `repo=${encodeURIComponent(repo)}&` : ""}${type ? `type=${encodeURIComponent(type)}&` : ""}limit=${limit}&offset=${offset}`
      ),

    getNode: (id: string) => request<GraphNode>(`/api/v1/graph/nodes/${encodeURIComponent(id)}`),

    getNeighbours: (id: string, relationship?: string, direction = "both", limit = 50) =>
      request<GraphNode[]>(
        `/api/v1/graph/nodes/${encodeURIComponent(id)}/neighbours?direction=${direction}&limit=${limit}${relationship ? `&relationship=${encodeURIComponent(relationship)}` : ""}`
      ),

    findPath: (source: string, target: string, maxDepth = 5) =>
      request<PathResult>(
        `/api/v1/graph/paths?source=${encodeURIComponent(source)}&target=${encodeURIComponent(target)}&max_depth=${maxDepth}`
      ),

    build: (path: string, branch = "main", skipScan = false, skipParse = false) =>
      request<BuildStats>("/api/v1/graph/build", {
        method: "POST",
        body: JSON.stringify({ path, branch, skip_scan: skipScan, skip_parse: skipParse }),
      }),
  },

  // ── Search (Phase 4) ────────────────────────────────────────────────────────
  search: {
    query: (q: string, repo?: string, topK = 10, scoreThreshold = 0) =>
      request<SearchResult[]>(
        `/api/v1/search?q=${encodeURIComponent(q)}${repo ? `&repo=${encodeURIComponent(repo)}` : ""}&top_k=${topK}&score_threshold=${scoreThreshold}`
      ),
  },

  // ── Chat SSE (Phase 5) ────────────────────────────────────────────────────
  chat: {
    /**
     * Open an SSE stream for a chat message.
     * Returns the raw Response — caller iterates with ReadableStream.
     */
    stream: (
      message: string,
      repositoryId?: string,
      topK = 8,
      model?: string
    ): Promise<Response> => {
      const url = `${BASE_URL}/api/v1/chat`;
      return fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message,
          repository_id: repositoryId ?? null,
          top_k: topK,
          model: model ?? null,
          max_tokens: 1024,
          temperature: 0.2,
        }),
      });
    },
  },

  // ── Review (Phase 5) ─────────────────────────────────────────────────────
  review: {
    diff: (diff: string, repositoryId?: string) =>
      request<DiffReview>("/api/v1/review/diff", {
        method: "POST",
        body: JSON.stringify({ diff, repository_id: repositoryId ?? null }),
      }),
  },
};
