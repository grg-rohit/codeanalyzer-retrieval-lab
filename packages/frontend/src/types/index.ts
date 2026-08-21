/**
 * Shared TypeScript types for the CodeAnalyzer frontend.
 * These mirror the Pydantic models on the backend.
 * Updated each phase as new entities are added.
 */

export type RuntimeMode = "auto" | "local" | "cloud" | "hybrid";

export interface Repository {
  id: string;
  name: string;
  path: string;
  branch: string;
  commit: string;
  scanned_at: string | null;
}

export interface FileEntity {
  id: string;
  repository_id: string;
  path: string;
  language: string | null;
  size_bytes: number;
  content_hash: string;
}

export interface GraphNode {
  id: string;
  entity_type: string;
  properties: Record<string, unknown>;
}

export interface GraphEdge {
  source_id: string;
  target_id: string;
  relationship: string;
}

export interface SearchResult {
  id: string;
  score: number;
  entity_type: string;
  file_path: string;
  start_line: number;
  end_line: number;
  snippet: string;
}

export interface ChatMessage {
  role: "user" | "assistant" | "system";
  content: string;
  sources?: SearchResult[];
}
