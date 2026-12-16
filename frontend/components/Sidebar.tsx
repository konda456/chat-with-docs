"use client";

import { useState, type ReactNode } from "react";
import type { Thread, User } from "@/lib/api";
import { Icon } from "./Icons";
import { ThemeToggle } from "./ThemeToggle";

type Props = {
  user: User;
  threads: Thread[];
  threadId: number | null;
  docCount: number;
  onSelectThread: (id: number | null) => void;
  onDeleteThread: (id: number) => void;
  onLogout: () => void;
  onClose: () => void;
  /** The documents tab. */
  children: ReactNode;
};

export function Sidebar({ user, threads, threadId, docCount, onSelectThread, onDeleteThread, onLogout, onClose, children }: Props) {
  const [tab, setTab] = useState<"chats" | "documents">("chats");
  const tabs = [
    { id: "chats", label: "Chats", count: threads.length },
    { id: "documents", label: "Documents", count: docCount },
  ] as const;

  return (
    <div className="flex h-full flex-col border-r border-line bg-panel">
      <div className="flex items-center gap-2 p-3">
        <button className="btn-outline flex-1" onClick={() => onSelectThread(null)}>
          <Icon name="plus" /> New chat
        </button>
        <button className="btn-icon lg:hidden" onClick={onClose} aria-label="Close menu">
          <Icon name="close" />
        </button>
      </div>

      <div className="flex gap-4 border-b border-line px-4">
        {tabs.map((t) => (
          <button
            key={t.id}
            aria-pressed={tab === t.id}
            onClick={() => setTab(t.id)}
            className={`-mb-px cursor-pointer border-b-2 pb-2 pt-1 text-sm font-medium ${
              tab === t.id ? "border-accent text-fg" : "border-transparent text-muted hover:text-fg"
            }`}
          >
            {t.label} <span className="font-normal tabular-nums text-subtle">{t.count}</span>
          </button>
        ))}
      </div>

      {tab === "chats" && (
        <nav aria-label="Chats" className="min-h-0 flex-1 overflow-y-auto p-2">
          {threads.length === 0 && <p className="p-2 text-sm text-subtle">Your chats will appear here.</p>}
          <ul className="space-y-0.5">
            {threads.map((t) => (
              <li
                key={t.id}
                className={`group flex items-center rounded-lg ${t.id === threadId ? "bg-hover" : "hover:bg-hover"}`}
              >
                <button
                  className="min-w-0 flex-1 cursor-pointer truncate px-3 py-2 text-left text-sm"
                  aria-current={t.id === threadId ? "page" : undefined}
                  title={t.title}
                  onClick={() => onSelectThread(t.id)}
                >
                  {t.title}
                </button>
                {/* Revealed on hover with a mouse; always visible on touch screens. */}
                <button
                  className="mr-1 cursor-pointer rounded p-1.5 text-subtle hover:text-bad pointer-fine:opacity-0 pointer-fine:focus-visible:opacity-100 pointer-fine:group-hover:opacity-100"
                  aria-label={`Delete chat: ${t.title}`}
                  title="Delete chat"
                  onClick={() => {
                    if (window.confirm(`Delete the chat “${t.title}”?`)) onDeleteThread(t.id);
                  }}
                >
                  <Icon name="trash" />
                </button>
              </li>
            ))}
          </ul>
        </nav>
      )}
      {/* Stays mounted so an upload in progress keeps its status when the tab changes. */}
      <div className={tab === "documents" ? "min-h-0 flex-1" : "hidden"}>{children}</div>

      <div className="flex items-center border-t border-line py-2 pl-4 pr-2">
        <span className="min-w-0 flex-1 truncate text-sm text-muted" title={user.email}>
          {user.email}
        </span>
        <ThemeToggle />
        <button className="btn-icon" onClick={onLogout} aria-label="Log out" title="Log out">
          <Icon name="logout" />
        </button>
      </div>
    </div>
  );
}
