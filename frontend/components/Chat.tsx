"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, pageLabel, type Message, type Source, type Thread } from "@/lib/api";
import { AnswerText } from "./RichText";

type Props = {
  selectedDocs: number[];
  hasReadyDocs: boolean;
  onShowSource: (s: Source, question: string) => void;
};

export function Chat({ selectedDocs, hasReadyDocs, onShowSource }: Props) {
  const [threads, setThreads] = useState<Thread[]>([]);
  const [threadId, setThreadId] = useState<number | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const [error, setError] = useState("");
  const bottom = useRef<HTMLDivElement>(null);

  // Explicit selection (not an effect on threadId), so creating a thread mid-send can't wipe messages.
  const selectThread = useCallback(async (id: number | null) => {
    setThreadId(id);
    setError("");
    if (id === null) {
      setMessages([]);
      return;
    }
    try {
      setMessages((await api.thread(id)).messages);
    } catch {
      setMessages([]);
    }
  }, []);

  useEffect(() => {
    api.threads().then((t) => {
      setThreads(t);
      if (t.length) selectThread(t[0].id);
    });
  }, [selectThread]);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, pending]);

  async function send(e?: React.FormEvent) {
    e?.preventDefault();
    const q = input.trim();
    if (!q || pending) return;
    setError("");
    setPending(q);
    setInput("");
    try {
      let tid = threadId;
      if (tid === null) {
        const t = await api.createThread();
        tid = t.id;
        setThreadId(t.id);
      }
      const r = await api.ask(tid, q, selectedDocs);
      setMessages((m) => [...m, r.user_message, r.assistant_message]);
      setThreads(await api.threads());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
      setInput(q);
    } finally {
      setPending(null);
    }
  }

  async function removeThread() {
    if (threadId === null || !window.confirm("Delete this chat?")) return;
    await api.deleteThread(threadId);
    const t = await api.threads();
    setThreads(t);
    selectThread(t.length ? t[0].id : null);
  }

  const questionFor = (i: number) => (i > 0 && messages[i - 1].role === "user" ? messages[i - 1].content : "");

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2 border-b border-slate-200 bg-white px-4 py-2.5">
        <select
          className="input max-w-xs py-1.5"
          value={threadId ?? ""}
          onChange={(e) => selectThread(e.target.value ? Number(e.target.value) : null)}
        >
          {threadId === null && <option value="">New chat</option>}
          {threads.map((t) => (
            <option key={t.id} value={t.id}>
              {t.title}
            </option>
          ))}
        </select>
        <button className="btn-ghost" onClick={() => selectThread(null)}>
          + New chat
        </button>
        {threadId !== null && (
          <button className="btn-ghost ml-auto text-slate-400" onClick={removeThread}>
            Delete chat
          </button>
        )}
      </div>

      <div className="flex-1 overflow-y-auto px-4 py-6">
        <div className="mx-auto max-w-3xl space-y-6">
          {messages.length === 0 && !pending && (
            <div className="mt-16 text-center text-slate-500">
              <p className="text-lg font-medium text-slate-700">Ask a question about your documents</p>
              <p className="mt-2 text-sm">
                {hasReadyDocs
                  ? "Answers come only from your active document versions, with citations you can check."
                  : "Upload a document on the left first."}
              </p>
            </div>
          )}
          {messages.map((m, i) =>
            m.role === "user" ? (
              <div key={m.id} className="flex justify-end">
                <div className="max-w-[80%] whitespace-pre-wrap rounded-2xl rounded-br-sm bg-indigo-600 px-4 py-2 text-sm text-white">
                  {m.content}
                </div>
              </div>
            ) : (
              <AssistantMessage key={m.id} m={m} onShowSource={(s) => onShowSource(s, questionFor(i))} />
            ),
          )}
          {pending && (
            <>
              <div className="flex justify-end">
                <div className="max-w-[80%] whitespace-pre-wrap rounded-2xl rounded-br-sm bg-indigo-600 px-4 py-2 text-sm text-white">
                  {pending}
                </div>
              </div>
              <div className="flex items-center gap-2 text-sm text-slate-400">
                <span className="h-2 w-2 animate-pulse rounded-full bg-indigo-400" />
                Searching your documents…
              </div>
            </>
          )}
          <div ref={bottom} />
        </div>
      </div>

      <form onSubmit={send} className="border-t border-slate-200 bg-white p-4">
        <div className="mx-auto max-w-3xl">
          {error && <p className="mb-2 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
          <div className="flex gap-2">
            <textarea
              className="input min-h-[44px] resize-none"
              rows={1}
              placeholder={hasReadyDocs ? "Ask about your documents…" : "Upload a document to start"}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  send();
                }
              }}
              maxLength={4000}
            />
            <button className="btn-primary px-5" disabled={!input.trim() || !!pending}>
              Ask
            </button>
          </div>
          {selectedDocs.length > 0 && (
            <p className="mt-1.5 text-xs text-indigo-700">Searching only {selectedDocs.length} selected document(s).</p>
          )}
        </div>
      </form>
    </div>
  );
}

function AssistantMessage({ m, onShowSource }: { m: Message; onShowSource: (s: Source) => void }) {
  const byNum = new Map(m.citations.map((c) => [c.number, c]));
  if (m.redacted) {
    return <div className="rounded-xl border border-dashed border-slate-300 px-4 py-3 text-sm italic text-slate-400">{m.content}</div>;
  }
  return (
    <div className="space-y-3">
      <div
        className={`rounded-2xl rounded-bl-sm border px-4 py-3 text-sm ${
          m.grounded ? "border-slate-200 bg-white" : "border-amber-200 bg-amber-50 text-amber-900"
        }`}
      >
        <AnswerText text={m.content} citations={[...byNum.keys()]} onCite={(n) => onShowSource(byNum.get(n)!)} />
      </div>
      {m.citations.length > 0 && (
        <div className="grid gap-2 sm:grid-cols-2">
          {m.citations.map((c) => (
            <button
              key={c.number}
              onClick={() => onShowSource(c)}
              className="group rounded-lg border border-slate-200 bg-white p-2.5 text-left text-xs transition hover:border-indigo-300 hover:shadow-sm"
            >
              <div className="flex items-center gap-1.5">
                <span className="inline-flex h-5 min-w-5 items-center justify-center rounded bg-indigo-100 px-1 font-semibold text-indigo-700">
                  {c.number}
                </span>
                <span className="truncate font-medium text-slate-800">{c.document_title}</span>
              </div>
              <p className="mt-1 text-slate-500">
                v{c.version_no}
                {!c.is_active && <span className="text-amber-600"> (superseded)</span>}
                {pageLabel(c) && ` · ${pageLabel(c)}`}
                {c.kind === "table" && " · table"}
                {c.section && ` · ${c.section}`}
              </p>
              <p className="mt-1 line-clamp-2 text-slate-600">{c.content.replace(/\s+/g, " ").slice(0, 220)}</p>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
