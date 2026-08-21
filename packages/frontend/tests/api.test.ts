/**
 * API client unit tests — tests the typed wrappers in src/lib/api.ts.
 * All fetch calls are mocked; no real network requests are made.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";

// Mock global fetch before importing the module
const mockFetch = vi.fn();
vi.stubGlobal("fetch", mockFetch);

function mockOk(data: unknown) {
  return Promise.resolve({
    ok: true,
    status: 200,
    json: () => Promise.resolve(data),
    text: () => Promise.resolve(""),
  } as Response);
}

function mockError(status: number, text = "Error") {
  return Promise.resolve({
    ok: false,
    status,
    statusText: "Bad Request",
    text: () => Promise.resolve(text),
    json: () => Promise.resolve({}),
  } as Response);
}

describe("api.health.get", () => {
  beforeEach(() => mockFetch.mockReset());

  it("calls /health", async () => {
    const { api } = await import("@/lib/api");
    mockFetch.mockReturnValueOnce(mockOk({ status: "ok", mode: "local", version: "0.1.0", services: [] }));
    const result = await api.health.get();
    expect(result.status).toBe("ok");
    expect(mockFetch).toHaveBeenCalledWith(expect.stringContaining("/health"), expect.any(Object));
  });

  it("throws on non-ok response", async () => {
    const { api } = await import("@/lib/api");
    mockFetch.mockReturnValueOnce(mockError(500));
    await expect(api.health.get()).rejects.toThrow("500");
  });
});

describe("api.repositories", () => {
  beforeEach(() => mockFetch.mockReset());

  it("list calls /api/v1/repositories", async () => {
    const { api } = await import("@/lib/api");
    mockFetch.mockReturnValueOnce(mockOk([]));
    await api.repositories.list();
    expect(mockFetch).toHaveBeenCalledWith(
      expect.stringContaining("/api/v1/repositories"),
      expect.any(Object)
    );
  });

  it("get calls /api/v1/repositories/:id", async () => {
    const { api } = await import("@/lib/api");
    mockFetch.mockReturnValueOnce(mockOk({ id: "r1", name: "test" }));
    const result = await api.repositories.get("r1");
    expect((result as { id: string }).id).toBe("r1");
  });

  it("scan POSTs to /api/v1/repositories/scan", async () => {
    const { api } = await import("@/lib/api");
    mockFetch.mockReturnValueOnce(mockOk({ repository_id: "repo-abc", total_files: 5 }));
    const stats = await api.repositories.scan("/workspace");
    expect(stats.repository_id).toBe("repo-abc");
    const call = mockFetch.mock.calls[0];
    expect(call[1].method).toBe("POST");
    expect(call[0]).toContain("/repositories/scan");
  });
});

describe("api.graph", () => {
  beforeEach(() => mockFetch.mockReset());

  it("listNodes calls /api/v1/graph/nodes", async () => {
    const { api } = await import("@/lib/api");
    mockFetch.mockReturnValueOnce(mockOk([]));
    await api.graph.listNodes();
    expect(mockFetch).toHaveBeenCalledWith(
      expect.stringContaining("/graph/nodes"),
      expect.any(Object)
    );
  });

  it("listNodes passes repo and type filters", async () => {
    const { api } = await import("@/lib/api");
    mockFetch.mockReturnValueOnce(mockOk([]));
    await api.graph.listNodes("repo-x", "class");
    const url = mockFetch.mock.calls[0][0] as string;
    expect(url).toContain("repo=repo-x");
    expect(url).toContain("type=class");
  });

  it("findPath encodes source and target", async () => {
    const { api } = await import("@/lib/api");
    mockFetch.mockReturnValueOnce(mockOk({ nodes: [], edges: [] }));
    await api.graph.findPath("node a", "node b");
    const url = mockFetch.mock.calls[0][0] as string;
    expect(url).toContain("source=node%20a");
    expect(url).toContain("target=node%20b");
  });

  it("build POSTs to /api/v1/graph/build", async () => {
    const { api } = await import("@/lib/api");
    mockFetch.mockReturnValueOnce(mockOk({ repository_id: "r1", nodes_upserted: 10 }));
    const stats = await api.graph.build("/workspace");
    expect(stats.nodes_upserted).toBe(10);
    expect(mockFetch.mock.calls[0][1].method).toBe("POST");
  });
});

describe("api.search", () => {
  beforeEach(() => mockFetch.mockReset());

  it("query calls /api/v1/search with q param", async () => {
    const { api } = await import("@/lib/api");
    mockFetch.mockReturnValueOnce(mockOk([]));
    await api.search.query("database model");
    const url = mockFetch.mock.calls[0][0] as string;
    expect(url).toContain("/api/v1/search");
    expect(url).toContain("q=database%20model");
  });

  it("query passes repo filter when provided", async () => {
    const { api } = await import("@/lib/api");
    mockFetch.mockReturnValueOnce(mockOk([]));
    await api.search.query("foo", "repo-abc");
    const url = mockFetch.mock.calls[0][0] as string;
    expect(url).toContain("repo=repo-abc");
  });

  it("returns typed search results", async () => {
    const { api } = await import("@/lib/api");
    const fakeResult = {
      id: "chk-1", score: 0.9, entity_type: "function",
      file_path: "src/a.py", start_line: 1, end_line: 10,
      repository_id: "r1", entity_id: "e1",
    };
    mockFetch.mockReturnValueOnce(mockOk([fakeResult]));
    const results = await api.search.query("auth");
    expect(results[0].file_path).toBe("src/a.py");
    expect(results[0].score).toBe(0.9);
  });
});

describe("api.chat.stream", () => {
  beforeEach(() => mockFetch.mockReset());

  it("calls /api/v1/chat with POST", async () => {
    const { api } = await import("@/lib/api");
    mockFetch.mockReturnValueOnce(Promise.resolve({ ok: true, body: null } as Response));
    await api.chat.stream("hello");
    expect(mockFetch.mock.calls[0][1].method).toBe("POST");
    expect(mockFetch.mock.calls[0][0]).toContain("/api/v1/chat");
  });

  it("includes message in body", async () => {
    const { api } = await import("@/lib/api");
    mockFetch.mockReturnValueOnce(Promise.resolve({ ok: true, body: null } as Response));
    await api.chat.stream("what does UserService do?");
    const body = JSON.parse(mockFetch.mock.calls[0][1].body as string);
    expect(body.message).toBe("what does UserService do?");
  });

  it("passes repository_id when provided", async () => {
    const { api } = await import("@/lib/api");
    mockFetch.mockReturnValueOnce(Promise.resolve({ ok: true, body: null } as Response));
    await api.chat.stream("hello", "repo-xyz");
    const body = JSON.parse(mockFetch.mock.calls[0][1].body as string);
    expect(body.repository_id).toBe("repo-xyz");
  });
});

describe("api.review.diff", () => {
  beforeEach(() => mockFetch.mockReset());

  it("POSTs diff to /api/v1/review/diff", async () => {
    const { api } = await import("@/lib/api");
    mockFetch.mockReturnValueOnce(mockOk({
      summary: "test", risk_areas: [], suggestions: [], changed_entities: [], model: "m", usage: {},
    }));
    const result = await api.review.diff("--- a\n+++ b\n");
    expect(result.summary).toBe("test");
    expect(mockFetch.mock.calls[0][1].method).toBe("POST");
  });
});
