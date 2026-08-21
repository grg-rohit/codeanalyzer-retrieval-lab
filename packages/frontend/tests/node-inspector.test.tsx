/**
 * NodeInspector component tests.
 */

import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { NodeInspector } from "@/components/NodeInspector";
import type { GraphNode } from "@/lib/api";

const sampleNode: GraphNode = {
  id: "func-abc123",
  entity_type: "function",
  repository_id: "repo-x",
  branch: "main",
  confidence: 1.0,
  properties: {
    name: "getUserById",
    source_file: "src/users.py",
    start_line: 10,
    end_line: 25,
  },
};

describe("NodeInspector", () => {
  it("renders null when no node is selected", () => {
    const { container } = render(<NodeInspector node={null} onClose={vi.fn()} />);
    expect(container.firstChild).toBeNull();
  });

  it("displays entity_type", () => {
    render(<NodeInspector node={sampleNode} onClose={vi.fn()} />);
    expect(screen.getByText("function")).toBeInTheDocument();
  });

  it("displays node name from properties", () => {
    render(<NodeInspector node={sampleNode} onClose={vi.fn()} />);
    // The name legitimately appears twice — the heading and the properties
    // list both show it by design.
    expect(screen.getAllByText("getUserById").length).toBeGreaterThan(0);
  });

  it("shows repository_id", () => {
    render(<NodeInspector node={sampleNode} onClose={vi.fn()} />);
    expect(screen.getByText("repo-x")).toBeInTheDocument();
  });

  it("shows confidence", () => {
    render(<NodeInspector node={sampleNode} onClose={vi.fn()} />);
    expect(screen.getByText("1.00")).toBeInTheDocument();
  });

  it("calls onClose when × is clicked", () => {
    const onClose = vi.fn();
    render(<NodeInspector node={sampleNode} onClose={onClose} />);
    fireEvent.click(screen.getByLabelText("Close inspector"));
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("has accessible aside label", () => {
    render(<NodeInspector node={sampleNode} onClose={vi.fn()} />);
    expect(screen.getByRole("complementary", { name: "Node inspector" })).toBeInTheDocument();
  });
});
