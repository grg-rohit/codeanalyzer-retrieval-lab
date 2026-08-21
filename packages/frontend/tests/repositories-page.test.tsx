/**
 * /repositories page component tests.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";

vi.mock("@/lib/api", () => ({
  api: {
    repositories: {
      list: vi.fn(),
      scan: vi.fn(),
    },
    entities: {
      parse: vi.fn(),
    },
    graph: {
      build: vi.fn(),
    },
  },
}));

import RepositoriesPage from "@/app/repositories/page";
import { api } from "@/lib/api";

const mockList = vi.mocked(api.repositories.list);
const mockScan = vi.mocked(api.repositories.scan);
const mockParse = vi.mocked(api.entities.parse);
const mockBuild = vi.mocked(api.graph.build);

describe("RepositoriesPage", () => {
  beforeEach(() => {
    mockList.mockReset();
    mockScan.mockReset();
    mockParse.mockReset();
    mockBuild.mockReset();
    mockList.mockResolvedValue([]);
  });

  it("renders heading and add form", async () => {
    render(<RepositoriesPage />);
    await waitFor(() => expect(screen.getByText("Repositories")).toBeInTheDocument());
    expect(screen.getByLabelText("Repository path")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /scan/i })).toBeInTheDocument();
  });

  it("shows empty state when no repos", async () => {
    render(<RepositoriesPage />);
    await waitFor(() =>
      expect(screen.getByText(/no repositories scanned yet/i)).toBeInTheDocument()
    );
  });

  it("renders repository list when repos exist", async () => {
    mockList.mockResolvedValueOnce([
      {
        id: "repo-1", name: "myrepo", path: "/code/myrepo",
        branch: "main", commit_hash: "abc", scanned_at: null,
        repository_id: "repo-1",
      },
    ]);
    render(<RepositoriesPage />);
    await waitFor(() => expect(screen.getByText("myrepo")).toBeInTheDocument());
    expect(screen.getByText("/code/myrepo")).toBeInTheDocument();
  });

  it("scan button disabled when input empty", async () => {
    render(<RepositoriesPage />);
    await waitFor(() => expect(screen.getByRole("button", { name: /scan/i })).toBeDisabled());
  });

  it("scan button enabled when path provided", async () => {
    render(<RepositoriesPage />);
    fireEvent.change(screen.getByLabelText("Repository path"), {
      target: { value: "/workspace" },
    });
    expect(screen.getByRole("button", { name: /scan/i })).not.toBeDisabled();
  });

  it("calls scan → parse → build in sequence", async () => {
    mockScan.mockResolvedValueOnce({
      repository_id: "repo-abc", total_files: 10, new_files: 10,
      updated_files: 0, skipped_unchanged: 0, skipped_secret: 0,
      skipped_binary: 0, errors: 0,
    });
    mockParse.mockResolvedValueOnce({
      repository_id: "repo-abc", files_parsed: 8, files_skipped_unchanged: 0,
      files_skipped_secret: 0, files_skipped_unsupported: 0,
      entities_upserted: 30, relationships_upserted: 15, errors: 0,
    });
    mockBuild.mockResolvedValueOnce({
      repository_id: "repo-abc", files_scanned: 0, files_parsed: 0,
      nodes_upserted: 30, edges_upserted: 15, errors: 0,
    });
    mockList.mockResolvedValue([]);

    render(<RepositoriesPage />);
    fireEvent.change(screen.getByLabelText("Repository path"), {
      target: { value: "/workspace" },
    });
    fireEvent.click(screen.getByRole("button", { name: /scan/i }));

    await waitFor(() => expect(mockScan).toHaveBeenCalledWith("/workspace"));
    await waitFor(() => expect(mockParse).toHaveBeenCalledWith("/workspace"));
    await waitFor(() => expect(mockBuild).toHaveBeenCalled());
  });

  it("renders accessible repo list label", async () => {
    mockList.mockResolvedValueOnce([
      {
        id: "r1", name: "repo", path: "/p", branch: "main",
        commit_hash: "", scanned_at: null, repository_id: "r1",
      },
    ]);
    render(<RepositoriesPage />);
    await waitFor(() => expect(screen.getByLabelText("Repository list")).toBeInTheDocument());
  });
});
