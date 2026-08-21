/**
 * /graph page component tests.
 * GraphCanvas uses a dynamic Cytoscape import — mocked to avoid canvas issues in jsdom.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";

// Mock GraphCanvas and NodeInspector so tests don't need a real canvas
vi.mock("@/components/GraphCanvas", () => ({
  GraphCanvas: ({ nodes, onNodeClick }: {
    nodes: { id: string; entity_type: string; properties: Record<string, unknown> }[];
    onNodeClick?: (n: unknown) => void;
  }) => (
    <div data-testid="graph-canvas">
      {nodes.map((n) => (
        <button key={n.id} onClick={() => onNodeClick?.(n)}>
          {(n.properties["name"] as string | undefined) ?? n.entity_type}
        </button>
      ))}
      {nodes.length === 0 && <span>No graph data</span>}
    </div>
  ),
}));

vi.mock("@/components/NodeInspector", () => ({
  NodeInspector: ({ node, onClose }: { node: unknown | null; onClose: () => void }) =>
    node ? (
      <aside aria-label="Node inspector">
        <span>{(node as { entity_type: string }).entity_type}</span>
        <button onClick={onClose}>Close</button>
      </aside>
    ) : null,
}));

vi.mock("@/lib/api", () => ({
  api: {
    graph: { listNodes: vi.fn() },
    relationships: { list: vi.fn() },
  },
}));

import GraphPage from "@/app/graph/page";
import { api } from "@/lib/api";

const mockListNodes = vi.mocked(api.graph.listNodes);
const mockListRels = vi.mocked(api.relationships.list);

function makeNode(id: string, type = "function") {
  return { id, entity_type: type, repository_id: "repo-x", branch: "main", confidence: 1.0, properties: { name: id } };
}

describe("GraphPage", () => {
  beforeEach(() => {
    mockListNodes.mockReset();
    mockListRels.mockReset();
    mockListNodes.mockResolvedValue([]);
    mockListRels.mockResolvedValue([]);
  });

  it("renders heading and filter controls", async () => {
    render(<GraphPage />);
    await waitFor(() => expect(screen.getByText("Graph Explorer")).toBeInTheDocument());
    expect(screen.getByLabelText("Filter by repository ID")).toBeInTheDocument();
    expect(screen.getByLabelText("Filter by entity type")).toBeInTheDocument();
  });

  it("calls listNodes on mount", async () => {
    render(<GraphPage />);
    await waitFor(() => expect(mockListNodes).toHaveBeenCalledOnce());
  });

  it("shows node count after load", async () => {
    mockListNodes.mockResolvedValueOnce([makeNode("n1"), makeNode("n2")]);
    render(<GraphPage />);
    await waitFor(() => expect(screen.getByText(/2 nodes/)).toBeInTheDocument());
  });

  it("shows empty state when no nodes", async () => {
    render(<GraphPage />);
    await waitFor(() => expect(screen.getByText("No graph data")).toBeInTheDocument());
  });

  it("opens node inspector on node click", async () => {
    mockListNodes.mockResolvedValueOnce([makeNode("func-1", "function")]);
    render(<GraphPage />);
    await waitFor(() => expect(screen.getByRole("button", { name: "func-1" })).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "func-1" }));
    expect(screen.getByRole("complementary", { name: "Node inspector" })).toBeInTheDocument();
  });

  it("closes inspector when onClose is called", async () => {
    mockListNodes.mockResolvedValueOnce([makeNode("n1")]);
    render(<GraphPage />);
    await waitFor(() => fireEvent.click(screen.getByRole("button", { name: "n1" })));
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("complementary", { name: "Node inspector" })).toBeNull();
  });

  it("passes type filter to listNodes when changed", async () => {
    render(<GraphPage />);
    await waitFor(() => expect(mockListNodes).toHaveBeenCalledOnce());
    mockListNodes.mockResolvedValueOnce([]);
    mockListRels.mockResolvedValueOnce([]);
    fireEvent.change(screen.getByLabelText("Filter by entity type"), { target: { value: "class" } });
    // repoFilter is empty, so the component passes `undefined` for the repo
    // arg — expect.anything() never matches undefined/null (a Jest/Vitest
    // matcher quirk), so it has to be asserted explicitly here instead.
    await waitFor(() =>
      expect(mockListNodes).toHaveBeenLastCalledWith(undefined, "class", 200)
    );
  });

  it("shows error message when fetch fails", async () => {
    mockListNodes.mockRejectedValueOnce(new Error("Network error"));
    render(<GraphPage />);
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Network error"));
  });

  it("refresh button triggers reload", async () => {
    render(<GraphPage />);
    await waitFor(() => expect(mockListNodes).toHaveBeenCalledOnce());
    mockListNodes.mockResolvedValueOnce([]);
    mockListRels.mockResolvedValueOnce([]);
    fireEvent.click(screen.getByRole("button", { name: /refresh/i }));
    await waitFor(() => expect(mockListNodes).toHaveBeenCalledTimes(2));
  });
});
