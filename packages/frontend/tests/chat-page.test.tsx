/**
 * /chat page component tests.
 *
 * SSE streaming is tested by mocking global fetch with a ReadableStream.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import ChatPage from "@/app/chat/page";

describe("ChatPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders heading, input, and send button", () => {
    render(renderChat());
    expect(screen.getByText("Chat")).toBeInTheDocument();
    expect(screen.getByLabelText("Chat input")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /send/i })).toBeInTheDocument();
  });

  it("send button disabled when input empty", () => {
    render(renderChat());
    expect(screen.getByRole("button", { name: /send/i })).toBeDisabled();
  });

  it("send button enabled when input has text", () => {
    render(renderChat());
    fireEvent.change(screen.getByLabelText("Chat input"), {
      target: { value: "What is the User class?" },
    });
    expect(screen.getByRole("button", { name: /send/i })).not.toBeDisabled();
  });

  it("shows empty prompt when no messages", () => {
    render(renderChat());
    expect(screen.getByText(/ask a question/i)).toBeInTheDocument();
  });

  it("adds user message to chat on send", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(buildSSEStream([
        { type: "chunk", text: "Hello back!" },
        { type: "done", sources: [] },
      ]))
    );

    render(renderChat());
    const input = screen.getByLabelText("Chat input");
    fireEvent.change(input, { target: { value: "Hello!" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() =>
      expect(screen.getByText("Hello!")).toBeInTheDocument()
    );
  });

  it("displays streamed assistant response", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(buildSSEStream([
        { type: "chunk", text: "The UserService " },
        { type: "chunk", text: "handles users." },
        { type: "done", sources: [] },
      ]))
    );

    render(renderChat());
    fireEvent.change(screen.getByLabelText("Chat input"), {
      target: { value: "Explain UserService" },
    });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() =>
      expect(screen.getByText(/The UserService.*handles users\./s)).toBeInTheDocument()
    );
  });

  it("renders source citations when provided", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(buildSSEStream([
        { type: "chunk", text: "answer" },
        {
          type: "done",
          sources: [{
            entity_id: "e1", entity_type: "function",
            file_path: "src/users.py", start_line: 10, end_line: 20, score: 0.95,
          }],
        },
      ]))
    );

    render(renderChat());
    fireEvent.change(screen.getByLabelText("Chat input"), { target: { value: "q" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() =>
      expect(screen.getByLabelText("Sources")).toBeInTheDocument()
    );
    expect(screen.getByText("src/users.py")).toBeInTheDocument();
  });

  it("clears input after sending", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(buildSSEStream([{ type: "done", sources: [] }]))
    );

    render(renderChat());
    const input = screen.getByLabelText("Chat input") as HTMLInputElement;
    fireEvent.change(input, { target: { value: "hello" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));
    await waitFor(() => expect(input.value).toBe(""));
  });

  it("chat message area has aria-live region", () => {
    render(renderChat());
    expect(screen.getByRole("region", { name: "Chat messages" })).toBeInTheDocument();
  });
});

// ── Helpers ────────────────────────────────────────────────────────────────────

function renderChat() {
  return <ChatPage />;
}

function buildSSEStream(events: object[]): ReadableStream {
  const encoder = new TextEncoder();
  const lines = events
    .map((e) => `data: ${JSON.stringify(e)}\n\n`)
    .join("");
  return new ReadableStream({
    start(controller) {
      controller.enqueue(encoder.encode(lines));
      controller.close();
    },
  });
}
