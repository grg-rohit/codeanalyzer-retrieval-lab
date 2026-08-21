/**
 * /search page component tests.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";

// Mock the api module
vi.mock("@/lib/api", () => ({
  api: {
    search: {
      query: vi.fn(),
    },
  },
}));

import SearchPage from "@/app/search/page";
import { api } from "@/lib/api";

const mockQuery = vi.mocked(api.search.query);

describe("SearchPage", () => {
  beforeEach(() => {
    mockQuery.mockReset();
  });

  it("renders search input and button", () => {
    render(<SearchPage />);
    expect(screen.getByRole("searchbox")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /search/i })).toBeInTheDocument();
  });

  it("search button is disabled when input is empty", () => {
    render(<SearchPage />);
    expect(screen.getByRole("button", { name: /search/i })).toBeDisabled();
  });

  it("search button is enabled when input has text", async () => {
    render(<SearchPage />);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "database model" } });
    expect(screen.getByRole("button", { name: /search/i })).not.toBeDisabled();
  });

  it("calls api.search.query on submit", async () => {
    mockQuery.mockResolvedValueOnce([]);
    render(<SearchPage />);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "auth service" } });
    fireEvent.click(screen.getByRole("button", { name: /search/i }));
    // The component only ever passes 3 args (q, repo, topK) and relies on
    // api.ts's `scoreThreshold = 0` default parameter for the 4th — a mock
    // replacement has no default of its own, so it only ever receives what
    // the caller explicitly passes.
    await waitFor(() => expect(mockQuery).toHaveBeenCalledWith("auth service", undefined, 10));
  });

  it("renders results after successful search", async () => {
    mockQuery.mockResolvedValueOnce([
      {
        id: "chk-1",
        score: 0.92,
        entity_type: "class",
        file_path: "src/auth.py",
        start_line: 10,
        end_line: 30,
        repository_id: "repo-x",
        entity_id: "e1",
      },
    ]);
    render(<SearchPage />);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "auth" } });
    fireEvent.click(screen.getByRole("button", { name: /search/i }));
    await waitFor(() => expect(screen.getByText("src/auth.py")).toBeInTheDocument());
    expect(screen.getByText("0.920")).toBeInTheDocument();
    expect(screen.getByText("class")).toBeInTheDocument();
  });

  it("shows empty state when no results", async () => {
    mockQuery.mockResolvedValueOnce([]);
    render(<SearchPage />);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "zzz" } });
    fireEvent.click(screen.getByRole("button", { name: /search/i }));
    await waitFor(() =>
      expect(screen.getByText(/no results found/i)).toBeInTheDocument()
    );
  });

  it("shows error message on failure", async () => {
    mockQuery.mockRejectedValueOnce(new Error("Service unavailable"));
    render(<SearchPage />);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "foo" } });
    fireEvent.click(screen.getByRole("button", { name: /search/i }));
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("Service unavailable")
    );
  });

  it("renders result list with accessible label", async () => {
    mockQuery.mockResolvedValueOnce([
      {
        id: "c1", score: 0.8, entity_type: "function", file_path: "f.py",
        start_line: 1, end_line: 5, repository_id: "r1", entity_id: "e1",
      },
      {
        id: "c2", score: 0.7, entity_type: "class", file_path: "g.py",
        start_line: 2, end_line: 8, repository_id: "r1", entity_id: "e2",
      },
    ]);
    render(<SearchPage />);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "q" } });
    fireEvent.click(screen.getByRole("button", { name: /search/i }));
    await waitFor(() => expect(screen.getByLabelText("Search results")).toBeInTheDocument());
  });
});
