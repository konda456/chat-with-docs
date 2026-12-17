"use client";

import { useEffect, useRef, useState } from "react";
import { pageLabel, shortUrl, type Doc, type Message, type Source } from "@/lib/api";
import { copyText } from "@/lib/clipboard";
import type { useChat } from "@/lib/useChat";
import { Icon } from "./Icons";
import { AnswerText } from "./RichText";

type Props = {
  chat: ReturnType<typeof useChat>;
  /** null while loading */
  docs: Doc[] | null;
  selectedDocs: number[];
  onClearSelection: () => void;
  onShowSource: (s: Source, question: string) => void;
};

/** Starters name a real document: questions too vague to match any text are refused. */
function starterQuestions(docs: Doc[]): string[] {
  if (docs.length === 0) return [];
  const title = (i: number) => `“${docs[Math.min(i, docs.length - 1)].title}”`;
  return [
    `What is ${title(0)} about?`,
    `What are the main points in ${title(1)}?`,
    `Which dates and numbers are mentioned in ${title(2)}?`,
  ];
}

export function Chat({ chat, docs, selectedDocs, onClearSelection, onShowSource }: Props) {
  const { messages, loading, error } = chat;
  const [input, setInput] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);

  const readyDocs = (docs ?? []).filter((d) => d.active_version !== null);
  const starters = starterQuestions(selectedDocs.length ? readyDocs.filter((d) => selectedDocs.includes(d.id)) : readyDocs);
  const noDocs = docs !== null && readyDocs.length === 0;
  const pending = chat.pending?.threadId === chat.threadId ? chat.pending : null;
  const empty = messages.length === 0 && !pending && !loading;

  useEffect(() => {
    if (messages.length || pending) bottom.current?.scrollIntoView({ behavior: pending ? "smooth" : "auto" });
  }, [messages, pending]);

  async function send() {
    const q = input.trim();
    if (!q || chat.pending) return;
    setInput("");
    // On failure put the question back, unless something new was typed meanwhile.
    if (!(await chat.send(q, selectedDocs))) setInput((cur) => cur || q);
  }

  const questionFor = (i: number) => (i > 0 && messages[i - 1].role === "user" ? messages[i - 1].content : "");

  return (
    <div className="flex h-full flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-6 lg:px-6">
        <div className="mx-auto max-w-3xl space-y-8">
          {loading && <p className="text-sm text-subtle">Loading chat…</p>}
          {empty && (
            <div className="pt-[10vh]">
              <h2 className="text-balance text-2xl font-semibold tracking-tight">Ask a question about your documents</h2>
              <p className="mt-2 text-muted">
                {noDocs
                  ? "Open the Documents tab and upload a file or add a website to start."
                  : "Answers come only from your files and websites, with citations you can check."}
              </p>
              {starters.length > 0 && (
                <ul className="mt-8 divide-y divide-line border-y border-line">
                  {starters.map((q) => (
                    <li key={q}>
                      <button
                        className="flex w-full cursor-pointer items-center gap-3 py-3 text-left text-sm text-muted transition-colors hover:text-fg"
                        onClick={() => {
                          setInput(q);
                          box.current?.focus();
                        }}
                      >
                        <span className="min-w-0 flex-1 break-words">{q}</span>
                        <Icon name="chevron" />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
          {messages.map((m, i) =>
            m.role === "user" ? (
              <Question key={m.id} text={m.content} />
            ) : (
              <AssistantMessage key={m.id} m={m} onShowSource={(s) => onShowSource(s, questionFor(i))} />
            ),
          )}
          {pending && (
            <>
              <Question text={pending.text} />
              <div className="flex items-center gap-2 text-sm text-muted" role="status">
                <span className="size-2 animate-pulse rounded-full bg-accent" />
                Searching your documents…
              </div>
            </>
          )}
          <div ref={bottom} />
        </div>
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          send();
        }}
        className="px-4 pb-4 lg:px-6"
      >
        <div className="mx-auto max-w-3xl">
          {error && (
            <p role="alert" className="mb-2 rounded-lg bg-bad-soft px-3 py-2 text-sm text-bad">
              {error}
            </p>
          )}
          {selectedDocs.length > 0 && (
            <p className="mb-2 flex items-center gap-2 text-xs text-accent">
              Searching only {selectedDocs.length} selected document{selectedDocs.length > 1 ? "s" : ""}.
              <button type="button" className="cursor-pointer underline underline-offset-2" onClick={onClearSelection}>
                Search all
              </button>
            </p>
          )}
          <div className="flex items-end gap-2 rounded-2xl border border-line bg-surface p-2 focus-within:border-accent">
            <textarea
              ref={box}
              className="field-sizing-content max-h-40 min-h-9 min-w-0 flex-1 resize-none bg-transparent px-2 py-1.5 text-base outline-none placeholder:text-subtle sm:text-sm sm:leading-6"
              rows={1}
              aria-label="Your question"
              placeholder={noDocs ? "Add a document or website to start" : "Ask about your documents…"}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  send();
                }
              }}
              maxLength={4000}
            />
            <button
              className="btn-primary size-9 shrink-0 p-0"
              disabled={!input.trim() || !!chat.pending}
              aria-label="Ask"
              title="Ask"
            >
              <Icon name="send" />
            </button>
          </div>
        </div>
      </form>
    </div>
  );
}

function Question({ text }: { text: string }) {
  return (
    <div className="flex justify-end">
      <div className="max-w-[85%] whitespace-pre-wrap break-words rounded-2xl bg-hover px-4 py-2.5 text-sm leading-relaxed">
        {text}
      </div>
    </div>
  );
}

function CopyButton({ text }: { text: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  useEffect(() => {
    if (state === "idle") return;
    const t = setTimeout(() => setState("idle"), 2000);
    return () => clearTimeout(t);
  }, [state]);
  return (
    <button
      type="button"
      className="btn-ghost -ml-2 px-2 py-1 text-xs"
      onClick={async () => setState((await copyText(text)) ? "copied" : "failed")}
    >
      <Icon name={state === "copied" ? "check" : "copy"} className="size-3.5" />
      <span aria-live="polite">{{ idle: "Copy answer", copied: "Copied", failed: "Could not copy" }[state]}</span>
    </button>
  );
}

function AssistantMessage({ m, onShowSource }: { m: Message; onShowSource: (s: Source) => void }) {
  const byNum = new Map(m.citations.map((c) => [c.number, c]));
  if (m.redacted) {
    return <div className="rounded-lg border border-dashed border-line px-4 py-3 text-sm italic text-subtle">{m.content}</div>;
  }
  if (!m.grounded) {
    return <div className="rounded-lg bg-warn-soft px-4 py-3 text-sm leading-relaxed text-warn">{m.content}</div>;
  }
  return (
    <div className="space-y-3">
      <div className="break-words text-[15px]">
        <AnswerText text={m.content} citations={[...byNum.keys()]} onCite={(n) => onShowSource(byNum.get(n)!)} />
      </div>
      {m.citations.length > 0 && (
        <div className="grid gap-2 sm:grid-cols-2">
          {m.citations.map((c) => (
            <button
              key={c.number}
              onClick={() => onShowSource(c)}
              className="min-w-0 cursor-pointer rounded-lg border border-line bg-surface p-3 text-left text-xs transition-colors hover:border-accent"
            >
              <div className="flex items-center gap-2">
                <span className="inline-flex h-5 min-w-5 items-center justify-center rounded bg-accent-soft px-1 font-semibold text-accent">
                  {c.number}
                </span>
                <span className="truncate font-medium">{c.document_title}</span>
              </div>
              <p className="mt-1.5 truncate text-subtle">
                v{c.version_no}
                {!c.is_active && <span className="text-warn"> (superseded)</span>}
                {pageLabel(c) && ` · ${pageLabel(c)}`}
                {c.source_url && ` · ${shortUrl(c.source_url)}`}
                {c.kind === "table" && " · table"}
                {c.section && ` · ${c.section}`}
              </p>
              <p className="mt-1 line-clamp-2 text-muted">{c.content.replace(/\s+/g, " ").slice(0, 220)}</p>
            </button>
          ))}
        </div>
      )}
      <CopyButton text={m.content} />
    </div>
  );
}
