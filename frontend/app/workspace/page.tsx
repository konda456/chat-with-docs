"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Chat } from "@/components/Chat";
import { DocumentManager } from "@/components/DocumentManager";
import { Icon } from "@/components/Icons";
import { Sidebar } from "@/components/Sidebar";
import { SourcePanel } from "@/components/SourcePanel";
import { ApiError, api, type Doc, type Source, type User } from "@/lib/api";
import { useChat } from "@/lib/useChat";

export default function WorkspacePage() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);

  useEffect(() => {
    api
      .me()
      .then(setUser)
      .catch(() => router.replace("/login"));
  }, [router]);

  if (!user) return <div className="grid h-dvh place-items-center text-sm text-subtle">Loading…</div>;
  return <Workspace user={user} />;
}

function Workspace({ user }: { user: User }) {
  const router = useRouter();
  const chat = useChat();
  const [docs, setDocs] = useState<Doc[] | null>(null); // null until first loaded
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [source, setSource] = useState<{ s: Source; q: string } | null>(null);
  const [menuOpen, setMenuOpen] = useState(false); // small screens only

  const loadDocs = useCallback(
    () =>
      api.documents().then(
        (d) => {
          setDocs(d);
          // Drop selections for documents that no longer exist.
          setSelected((sel) => new Set([...sel].filter((id) => d.some((x) => x.id === id))));
        },
        (e) => {
          if (e instanceof ApiError && e.status === 401) router.replace("/login");
        },
      ),
    [router],
  );

  useEffect(() => {
    loadDocs();
  }, [loadDocs]);

  // Poll while anything is still processing.
  const processing = docs?.some((d) => d.versions.some((v) => v.status === "pending" || v.status === "processing"));
  useEffect(() => {
    if (!processing) return;
    const t = setInterval(loadDocs, 2000);
    return () => clearInterval(t);
  }, [processing, loadDocs]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setMenuOpen(false);
      setSource(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  async function logout() {
    await api.logout().catch(() => {});
    router.replace("/login");
  }

  function openThread(id: number | null) {
    chat.select(id);
    setSource(null);
    setMenuOpen(false);
  }

  const title = chat.threads.find((t) => t.id === chat.threadId)?.title ?? "New chat";

  return (
    <div className="flex h-dvh overflow-hidden">
      {menuOpen && <div className="fixed inset-0 z-20 bg-black/40 lg:hidden" onClick={() => setMenuOpen(false)} />}
      <aside
        className={`fixed inset-y-0 left-0 z-30 w-80 max-w-[85vw] transition-[translate,visibility] duration-200 lg:static lg:shrink-0 ${
          menuOpen ? "" : "max-lg:invisible max-lg:-translate-x-full"
        }`}
      >
        <Sidebar
          user={user}
          threads={chat.threads}
          threadId={chat.threadId}
          docCount={docs?.length ?? 0}
          onSelectThread={openThread}
          onDeleteThread={(id) => {
            if (id === chat.threadId) setSource(null);
            chat.remove(id);
          }}
          onLogout={logout}
          onClose={() => setMenuOpen(false)}
        >
          <DocumentManager
            docs={docs ?? []}
            onChange={loadDocs}
            selected={selected}
            onToggleSelect={(id) =>
              setSelected((s) => {
                const n = new Set(s);
                if (n.has(id)) n.delete(id);
                else n.add(id);
                return n;
              })
            }
          />
        </Sidebar>
      </aside>

      <main className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 shrink-0 items-center gap-2 border-b border-line px-3 lg:px-6">
          <button className="btn-icon lg:hidden" onClick={() => setMenuOpen(true)} aria-label="Open menu">
            <Icon name="menu" className="size-5" />
          </button>
          <h1 className="truncate text-sm font-semibold">{title}</h1>
        </header>
        <div className="min-h-0 flex-1">
          <Chat
            chat={chat}
            docs={docs}
            selectedDocs={[...selected]}
            onClearSelection={() => setSelected(new Set())}
            onShowSource={(s, q) => setSource({ s, q })}
          />
        </div>
      </main>

      {source && (
        <>
          <div className="fixed inset-0 z-20 bg-black/40 xl:hidden" onClick={() => setSource(null)} />
          <div className="fixed inset-y-0 right-0 z-30 w-full max-w-md xl:static xl:w-[400px] xl:shrink-0">
            <SourcePanel source={source.s} question={source.q} onClose={() => setSource(null)} />
          </div>
        </>
      )}
    </div>
  );
}
