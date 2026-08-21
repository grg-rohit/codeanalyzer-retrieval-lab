"use client";

import { useRef, useState } from "react";
import type { ChatSource } from "@/lib/api";

interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources?: ChatSource[];
  streaming?: boolean;
}

export default function ChatPage() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [repoId, setRepoId] = useState("");
  const [sending, setSending] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  function scrollBottom() {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }

  async function sendMessage() {
    const text = input.trim();
    if (!text || sending) return;

    const userMsg: Message = {
      id: crypto.randomUUID(),
      role: "user",
      content: text,
    };
    const assistantId = crypto.randomUUID();
    const assistantMsg: Message = {
      id: assistantId,
      role: "assistant",
      content: "",
      streaming: true,
    };

    setMessages((prev) => [...prev, userMsg, assistantMsg]);
    setInput("");
    setSending(true);
    scrollBottom();

    try {
      const resp = await fetch("/api/v1/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: text,
          repository_id: repoId || null,
          top_k: 8,
          max_tokens: 1024,
          temperature: 0.2,
        }),
      });

      if (!resp.ok || !resp.body) {
        throw new Error(`HTTP ${resp.status}`);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const lines = buffer.split("\n");
        buffer = lines.pop() ?? "";

        for (const line of lines) {
          if (!line.startsWith("data: ")) continue;
          try {
            const event = JSON.parse(line.slice(6)) as {
              type: "chunk" | "done";
              text?: string;
              sources?: ChatSource[];
            };

            if (event.type === "chunk") {
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantId
                    ? { ...m, content: m.content + (event.text ?? "") }
                    : m
                )
              );
              scrollBottom();
            } else if (event.type === "done") {
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantId
                    ? { ...m, streaming: false, sources: event.sources ?? [] }
                    : m
                )
              );
            }
          } catch {
            // skip malformed event
          }
        }
      }
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantId
            ? {
                ...m,
                content: `Error: ${err instanceof Error ? err.message : "Request failed"}`,
                streaming: false,
              }
            : m
        )
      );
    } finally {
      setSending(false);
      scrollBottom();
    }
  }

  return (
    <div className="h-full flex flex-col gap-3">
      <div className="flex items-center gap-3">
        <h1 className="text-xl font-bold">Chat</h1>
        <input
          type="text"
          placeholder="Repository ID (optional)"
          value={repoId}
          onChange={(e) => setRepoId(e.target.value)}
          className="bg-gray-800 border border-gray-700 rounded px-2 py-1 text-sm w-56 focus:outline-none focus:border-brand-500"
          aria-label="Repository ID"
        />
      </div>

      {/* Message list */}
      <div
        className="flex-1 min-h-0 overflow-y-auto flex flex-col gap-4 pr-2"
        role="region"
        aria-live="polite"
        aria-label="Chat messages"
      >
        {messages.length === 0 && (
          <p className="text-gray-600 text-sm mt-8 text-center">
            Ask a question about your codebase.
          </p>
        )}

        {messages.map((msg) => (
          <div
            key={msg.id}
            className={`flex flex-col gap-1 ${msg.role === "user" ? "items-end" : "items-start"}`}
          >
            <div
              className={`max-w-[75%] rounded-xl px-4 py-3 text-sm leading-relaxed whitespace-pre-wrap ${
                msg.role === "user"
                  ? "bg-brand-700 text-white"
                  : "bg-gray-800 text-gray-100"
              }`}
            >
              {msg.content}
              {msg.streaming && (
                <span className="inline-block w-1.5 h-4 bg-current animate-pulse ml-0.5 align-text-bottom" />
              )}
            </div>

            {/* Source citations */}
            {msg.sources && msg.sources.length > 0 && (
              <ul className="flex flex-wrap gap-2 max-w-[75%]" aria-label="Sources">
                {msg.sources.map((src, i) => (
                  <li key={i}>
                    <span className="inline-flex items-center gap-1 bg-gray-900 border border-gray-700 rounded px-2 py-0.5 text-xs text-gray-400">
                      <span className="text-brand-400">{src.entity_type}</span>
                      <span>{src.file_path}</span>
                      <span className="text-gray-600">
                        L{src.start_line}–{src.end_line}
                      </span>
                      <span className="text-gray-600">({src.score.toFixed(3)})</span>
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        ))}
        <div ref={bottomRef} />
      </div>

      {/* Input bar */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          sendMessage();
        }}
        className="flex gap-2"
      >
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask about your codebase…"
          disabled={sending}
          className="flex-1 bg-gray-800 border border-gray-700 rounded-lg px-4 py-2 text-sm focus:outline-none focus:border-brand-500 disabled:opacity-50"
          aria-label="Chat input"
        />
        <button
          type="submit"
          disabled={sending || !input.trim()}
          className="bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white text-sm rounded-lg px-4 py-2 transition-colors"
        >
          {sending ? "…" : "Send"}
        </button>
      </form>
    </div>
  );
}
