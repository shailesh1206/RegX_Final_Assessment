import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FormEvent, useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { createSession, getMessages, listSessions } from "../api";
import { useUi } from "../store";
import type { Block, ChatMessage, RecordPage, ToolTrace } from "../types";
import { Blocks } from "./Blocks";

function latestExchangeStart(messages: ChatMessage[]): number {
  let assistant = -1;
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    if (messages[index].role === "assistant") {
      assistant = index;
      break;
    }
  }
  if (assistant < 0) return 0;
  for (let index = assistant - 1; index >= 0; index -= 1) {
    if (messages[index].role === "user") return index;
  }
  return assistant;
}

function formatWhen(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

function replyStatus(agent: string | undefined, tools: ToolTrace[]): string {
  const who = agent === "correction" ? "Correction" : agent === "analyst" ? "Analyst" : "Assistant";
  const current = [...tools].reverse().find((tool) => tool.state === "running") ?? tools[tools.length - 1];
  const phrases: Record<string, [string, string]> = {
    validate_records: ["checking the invoices", "writing the summary"],
    retrieve_records: ["opening the selected records", "preparing the explanation"],
    propose_correction: ["preparing a correction", "reviewing the proposal"],
    rule_catalog: ["reading the validation rules", "writing the explanation"],
    dataset_metrics: ["calculating the quality score", "writing the summary"],
    decide_proposal: ["recording your decision", "finishing the reply"],
    application_guide: ["checking how this workspace works", "writing the explanation"],
  };
  if (!current) return `${who} is reading your question`;
  const pair = phrases[current.tool] ?? ["working on your question", "writing the reply"];
  return `${who} is ${current.state === "running" ? pair[0] : pair[1]}`;
}

function suggestedQuestions(recordId: string | null): string[] {
  const questions = [
    "Summarize this dataset and show invalid records.",
    "Which records violate the validation rules?",
    "Show the breakdown of validation errors.",
  ];
  if (!recordId) return questions;
  questions.splice(
    2,
    0,
    `Why did record ${recordId} fail? Show the rule.`,
    `Suggest a fix for record ${recordId}.`,
  );
  return questions;
}

export function ChatPanel() {
  const queryClient = useQueryClient();
  const sessionId = useUi((state) => state.sessionId);
  const setSessionId = useUi((state) => state.setSessionId);
  const replaceFilters = useUi((state) => state.replaceFilters);
  const selectedRecords = useUi((state) => state.selected);
  const toggleSelected = useUi((state) => state.toggleSelected);
  const clearSelected = useUi((state) => state.clearSelected);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [simulate, setSimulate] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [showEarlier, setShowEarlier] = useState(false);
  const [pendingId, setPendingId] = useState<string | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const conversation = useRef<HTMLDivElement>(null);
  const sessions = useQuery({ queryKey: ["sessions"], queryFn: listSessions });
  const invalidTarget = useQuery({
    queryKey: ["invalid-target"],
    queryFn: async () => {
      const params = new URLSearchParams({
        status: "invalid",
        currency: "",
        rule: "",
        payment: "",
        q: "",
        sort: "record_id",
        direction: "asc",
        page: "1",
        page_size: "1",
      });
      const response = await fetch(`/api/records?${params}`);
      if (!response.ok) throw new Error("Could not load invalid records.");
      const body = (await response.json()) as RecordPage;
      return body.items[0]?.record_id ?? null;
    },
  });
  const prompts = suggestedQuestions(invalidTarget.data ?? null);

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "end" });
  }, [messages]);

  useEffect(() => {
    if (!sessionId || busy) return;
    let cancel = false;
    void getMessages(sessionId).then((body) => {
      if (cancel) return;
      setMessages(
        body.messages.map((message) => ({
          id: message.id,
          role: message.role,
          content: message.content,
          blocks: (message.payload.blocks || []) as Block[],
          tools: [],
          agent: message.payload.agent,
        })),
      );
    }).catch(() => undefined);
    return () => {
      cancel = true;
    };
  }, [sessionId, busy, invalidTarget.dataUpdatedAt]);

  const listedSessions = sessions.data ?? [];
  const currentSession = listedSessions.find((session) => session.id === sessionId);
  const latestStart = latestExchangeStart(messages);
  const visibleMessages = showEarlier ? messages : messages.slice(latestStart);
  const earlierCount = messages.length - visibleMessages.length;

  useEffect(() => {
    setShowEarlier(false);
  }, [sessionId]);

  useEffect(() => {
    if (!menuOpen) return;
    function close(event: MouseEvent) {
      if (!conversation.current?.contains(event.target as Node)) setMenuOpen(false);
    }
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [menuOpen]);

  function patch(id: string, updater: (message: ChatMessage) => ChatMessage) {
    setMessages((current) => current.map((message) => (message.id === id ? updater(message) : message)));
  }

  async function loadSession(id: string) {
    setSessionId(id);
    const body = await getMessages(id);
    setMessages(
      body.messages.map((message) => ({
        id: message.id,
        role: message.role,
        content: message.content,
        blocks: (message.payload.blocks || []) as Block[],
        tools: [],
        agent: message.payload.agent,
      })),
    );
  }

  async function newChat() {
    const session = await createSession();
    setSessionId(session.id);
    setMessages([]);
    await queryClient.invalidateQueries({ queryKey: ["sessions"] });
  }

  function applyEvent(id: string, event: { type: string; data: Record<string, unknown> }) {
    if (event.type === "session") {
      setSessionId(String(event.data.session_id));
    }
    if (event.type === "intent") {
      patch(id, (message) => ({ ...message, agent: String(event.data.agent || "") }));
    }
    if (event.type === "token") {
      patch(id, (message) => ({ ...message, content: message.content + String(event.data.text || "") }));
    }
    if (event.type === "tool_start") {
      const tool = { tool: String(event.data.tool), state: "running" } as ToolTrace;
      patch(id, (message) => ({ ...message, tools: [...message.tools, tool] }));
    }
    if (event.type === "tool_result" || event.type === "tool_error") {
      patch(id, (message) => {
        const tools = [...message.tools];
        let index = -1;
        for (let cursor = tools.length - 1; cursor >= 0; cursor -= 1) {
          if (tools[cursor].tool === event.data.tool && tools[cursor].state === "running") {
            index = cursor;
            break;
          }
        }
        if (index >= 0) {
          tools[index] = {
            ...tools[index],
            state: event.type === "tool_error" ? "error" : "done",
            preview: event.data.preview as Record<string, unknown> | undefined,
            message: event.data.message as string | undefined,
          };
        }
        return { ...message, tools };
      });
    }
    if (event.type === "structured") {
      const block = event.data as unknown as Block;
      if (block.type === "filter") replaceFilters(block.filters);
      patch(id, (message) => ({ ...message, blocks: [...message.blocks, block] }));
    }
    if (event.type === "error") {
      patch(id, (message) => ({ ...message, error: String(event.data.message || "The assistant failed.") }));
    }
  }

  async function send(text: string) {
    const trimmed = text.trim();
    if (!trimmed || busy) return;
    setBusy(true);
    const assistantId = crypto.randomUUID();
    setPendingId(assistantId);
    const failure = simulate;
    setSimulate(false);
    setDraft("");
    setMessages((current) => [
      ...current,
      { id: crypto.randomUUID(), role: "user", content: trimmed, blocks: [], tools: [] },
      { id: assistantId, role: "assistant", content: "", blocks: [], tools: [] },
    ]);
    try {
      const response = await fetch("/api/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: trimmed,
          session_id: useUi.getState().sessionId,
          selected_uids: useUi.getState().selected.map((record) => record.uid),
          simulate_failure: failure,
        }),
      });
      if (!response.ok || !response.body) throw new Error("The assistant could not start.");
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split("\n\n");
        buffer = parts.pop() ?? "";
        for (const part of parts) {
          const line = part.split("\n").find((item) => item.startsWith("data: "));
          if (!line) continue;
          applyEvent(assistantId, JSON.parse(line.slice(6)));
        }
      }
      clearSelected();
    } catch (error) {
      patch(assistantId, (message) => ({
        ...message,
        error: error instanceof Error ? error.message : "The request failed.",
      }));
    } finally {
      setPendingId(null);
      setBusy(false);
      await queryClient.invalidateQueries({ queryKey: ["sessions"] });
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    void send(draft);
  }

  function updateProposal(proposalId: string, status: string) {
    setMessages((current) =>
      current.map((message) => ({
        ...message,
        blocks: message.blocks.map((block) =>
          block.type === "correction" && block.proposal.id === proposalId
            ? { ...block, proposal: { ...block.proposal, status, approve_enabled: false } }
            : block,
        ),
      })),
    );
  }

  return (
    <section className="card chat">
      <div className="chat-head">
        <div>
          <h2>AI assistant</h2>
          <p className="note">Answers follow the records as they are now.</p>
        </div>
        <button type="button" className="new-chat" onClick={() => void newChat()}>New chat</button>
      </div>
      <div className="conversation" ref={conversation}>
        <button type="button" className="conversation-current" aria-expanded={menuOpen} onClick={() => setMenuOpen((open) => !open)}>
          <span>
            <small>Conversation</small>
            <strong>{currentSession?.title ?? (sessionId ? "New chat" : "Start a conversation")}</strong>
          </span>
          {currentSession && currentSession.status !== "neutral" && (
            <span className={`pill ${currentSession.status}`}>{currentSession.status === "valid" ? "Valid" : currentSession.detail || "Invalid"}</span>
          )}
          {currentSession?.status === "neutral" && currentSession.detail && <span className="conversation-detail">{currentSession.detail}</span>}
          <span className="conversation-chevron" aria-hidden="true">{menuOpen ? "▴" : "▾"}</span>
        </button>
        {menuOpen && (
          <ul className="conversation-menu">
            {listedSessions.length === 0 && <li className="conversation-empty">No saved conversations yet.</li>}
            {listedSessions.map((session) => (
              <li key={session.id}>
                <button
                  type="button"
                  className={session.id === sessionId ? "active" : ""}
                  onClick={() => {
                    setMenuOpen(false);
                    void loadSession(session.id);
                  }}
                >
                  <span className="conversation-copy">
                    <strong>{session.title}</strong>
                    {session.detail && <small>{session.detail}</small>}
                  </span>
                  {session.status !== "neutral" && (
                    <span className={`pill ${session.status}`}>{session.status === "valid" ? "Valid" : "Invalid"}</span>
                  )}
                  <time>{formatWhen(session.created_at)}</time>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      {messages.length === 0 && (
        <div className="suggestions">
          <p className="suggestions-label">Suggested questions</p>
          {invalidTarget.data && (
            <p className="note">Record {invalidTarget.data} is the first record that is still invalid.</p>
          )}
          {!invalidTarget.isLoading && invalidTarget.data === null && (
            <p className="note">No open failures, so the questions stay on the whole dataset.</p>
          )}
          {prompts.map((prompt) => (
            <button type="button" className="suggestion" key={prompt} onClick={() => void send(prompt)} disabled={busy}>
              {prompt}
            </button>
          ))}
        </div>
      )}
      <div className="transcript">
        {messages.length === 0 && (
          <p className="empty">Selected grid rows stay in context. Type a question below, or use one above.</p>
        )}
        {earlierCount > 0 && (
          <button type="button" className="earlier" onClick={() => setShowEarlier((open) => !open)}>
            {showEarlier ? "Hide earlier messages" : `${earlierCount} earlier ${earlierCount === 1 ? "message" : "messages"}`}
          </button>
        )}
        {visibleMessages.map((message) => {
          const waiting =
            message.role === "assistant" &&
            message.id === pendingId &&
            !message.content &&
            message.blocks.length === 0 &&
            !message.error;
          return (
            <article className={`bubble ${message.role}${waiting ? " loading" : ""}`} key={message.id}>
              {waiting ? (
                <div className="reply-loading" role="status" aria-live="polite">
                  <div className="reply-status">
                    <span className="dots" aria-hidden="true"><i /><i /><i /></span>
                    <span>{replyStatus(message.agent, message.tools)}</span>
                  </div>
                  <div className="reply-lines" aria-hidden="true">
                    <span /><span /><span />
                  </div>
                </div>
              ) : (
                <>
                  {message.content && (
                    <div className="markdown">
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown>
                    </div>
                  )}
                  {message.error && <div className="notice error">{message.error}</div>}
                  <Blocks blocks={message.blocks} onChange={updateProposal} />
                </>
              )}
            </article>
          );
        })}
        <div ref={bottom} />
      </div>
      <form className="composer" onSubmit={onSubmit}>
        {selectedRecords.length > 0 && (
          <div className="context-row">
            {selectedRecords.map((record) => (
              <span className="context-chip" key={record.uid}>
                <span className={`pill ${record.status}`}>{record.status}</span>
                <strong>Record {record.record_id}</strong>
                <span>{record.invoice_id || "No invoice id"}</span>
                <button type="button" aria-label={`Remove record ${record.record_id}`} onClick={() => toggleSelected(record)}>
                  ×
                </button>
              </span>
            ))}
          </div>
        )}
        <textarea
          value={draft}
          placeholder={selectedRecords.length ? "Ask about the selected records..." : "Ask about your data..."}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              void send(draft);
            }
          }}
        />
        <div className="composer-row">
          <label className="check">
            <input type="checkbox" checked={simulate} onChange={(event) => setSimulate(event.target.checked)} />
            Simulate tool failure
          </label>
          <button className="primary" type="submit" disabled={busy || !draft.trim()}>
            {busy ? "Working" : "Send"}
          </button>
        </div>
      </form>
    </section>
  );
}
