"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Chat } from "@/components/Chat";
import { DocumentManager } from "@/components/DocumentManager";
import { SourcePanel } from "@/components/SourcePanel";
import { ApiError, api, type Doc, type Source, type User } from "@/lib/api";

export default function Workspace() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [docs, setDocs] = useState<Doc[]>([]);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [source, setSource] = useState<{ s: Source; q: string } | null>(null);

  const loadDocs = useCallback(async () => {
    try {
      const d = await api.documents();
      setDocs(d);
      // Drop selections for documents that no longer exist.
      setSelected((sel) => new Set([...sel].filter((id) => d.some((x) => x.id === id))));
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) router.replace("/login");
    }
  }, [router]);

  useEffect(() => {
    api
      .me()
      .then((u) => {
        setUser(u);
        loadDocs();
      })
      .catch(() => router.replace("/login"));
  }, [router, loadDocs]);

  // Poll while anything is still processing.
  const processing = docs.some((d) => d.versions.some((v) => v.status === "pending" || v.status === "processing"));
  useEffect(() => {
    if (!processing) return;
    const t = setInterval(loadDocs, 2000);
    return () => clearInterval(t);
  }, [processing, loadDocs]);

  async function logout() {
    await api.logout().catch(() => {});
    router.replace("/login");
  }

  if (!user) return <div className="grid h-screen place-items-center text-sm text-slate-400">Loading…</div>;

  return (
    <div className="flex h-screen flex-col">
      <header className="flex items-center justify-between border-b border-slate-200 bg-white px-4 py-2">
        <h1 className="text-sm font-semibold">Chat with your documents</h1>
        <div className="flex items-center gap-3 text-sm">
          <span className="text-slate-500">{user.email}</span>
          <button className="btn-ghost" onClick={logout}>
            Log out
          </button>
        </div>
      </header>
      <div className="flex min-h-0 flex-1">
        <aside className="w-80 shrink-0 border-r border-slate-200 bg-white">
          <DocumentManager
            docs={docs}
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
        </aside>
        <main className="min-w-0 flex-1">
          <Chat
            selectedDocs={[...selected]}
            hasReadyDocs={docs.some((d) => d.active_version !== null)}
            onShowSource={(s, q) => setSource({ s, q })}
          />
        </main>
        {source && (
          <div className="w-[420px] shrink-0">
            <SourcePanel source={source.s} question={source.q} onClose={() => setSource(null)} />
          </div>
        )}
      </div>
    </div>
  );
}
