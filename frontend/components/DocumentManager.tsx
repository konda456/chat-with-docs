"use client";

import { useRef, useState } from "react";
import { api, formatBytes, type Doc, type DocVersion } from "@/lib/api";

const ACCEPT = ".pdf,.md,.markdown,.txt,.csv";

const STATUS_STYLE: Record<DocVersion["status"], string> = {
  pending: "bg-slate-100 text-slate-600",
  processing: "bg-amber-100 text-amber-800",
  ready: "bg-emerald-100 text-emerald-800",
  failed: "bg-red-100 text-red-700",
};

function StatusBadge({ v }: { v: DocVersion }) {
  const busy = v.status === "pending" || v.status === "processing";
  return (
    <span className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium ${STATUS_STYLE[v.status]}`}>
      {busy && <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-current" />}
      {v.status}
    </span>
  );
}

type Props = {
  docs: Doc[];
  onChange: () => void;
  selected: Set<number>;
  onToggleSelect: (id: number) => void;
};

export function DocumentManager({ docs, onChange, selected, onToggleSelect }: Props) {
  const fileInput = useRef<HTMLInputElement>(null);
  const versionInput = useRef<HTMLInputElement>(null);
  const [versionTarget, setVersionTarget] = useState<Doc | null>(null);
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [expanded, setExpanded] = useState<number | null>(null);
  const [dragging, setDragging] = useState(false);

  async function uploadFiles(files: FileList | File[], documentId?: number) {
    setBusy(true);
    setNotice(null);
    const msgs: string[] = [];
    let failed = false;
    for (const f of Array.from(files)) {
      try {
        const r = await api.upload(f, documentId);
        msgs.push(
          r.is_new_version
            ? `“${f.name}” uploaded as version ${r.version.version_no} of “${r.document.title}”. It replaces the active version once processed.`
            : `“${f.name}” uploaded.`,
        );
      } catch (e) {
        failed = true;
        msgs.push(`${f.name}: ${e instanceof Error ? e.message : "upload failed"}`);
      }
      onChange();
    }
    setNotice({ kind: failed ? "err" : "ok", text: msgs.join(" ") });
    setBusy(false);
  }

  async function run(action: () => Promise<unknown>, confirmText?: string) {
    if (confirmText && !window.confirm(confirmText)) return;
    try {
      await action();
      setNotice(null);
    } catch (e) {
      setNotice({ kind: "err", text: e instanceof Error ? e.message : "Action failed" });
    }
    onChange();
  }

  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-slate-200 p-4">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold">Documents</h2>
          <span className="text-xs text-slate-400">{docs.length}</span>
        </div>
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            if (e.dataTransfer.files.length) uploadFiles(e.dataTransfer.files);
          }}
          onClick={() => fileInput.current?.click()}
          className={`mt-3 cursor-pointer rounded-lg border-2 border-dashed px-3 py-4 text-center text-xs transition ${
            dragging ? "border-indigo-400 bg-indigo-50" : "border-slate-300 hover:border-indigo-300 hover:bg-slate-50"
          }`}
        >
          <p className="font-medium text-slate-700">{busy ? "Uploading…" : "Drop files or click to upload"}</p>
          <p className="mt-0.5 text-slate-400">PDF, Markdown, TXT, CSV. Same title = new version.</p>
        </div>
        <input
          ref={fileInput}
          type="file"
          accept={ACCEPT}
          multiple
          hidden
          onChange={(e) => {
            if (e.target.files?.length) uploadFiles(e.target.files);
            e.target.value = "";
          }}
        />
        <input
          ref={versionInput}
          type="file"
          accept={ACCEPT}
          hidden
          onChange={(e) => {
            if (e.target.files?.length && versionTarget) uploadFiles(e.target.files, versionTarget.id);
            e.target.value = "";
          }}
        />
        {notice && (
          <p
            className={`mt-3 rounded-md px-2.5 py-2 text-xs ${
              notice.kind === "ok" ? "bg-emerald-50 text-emerald-800" : "bg-red-50 text-red-700"
            }`}
          >
            {notice.text}
          </p>
        )}
      </div>

      <div className="flex-1 overflow-y-auto">
        {docs.length === 0 && (
          <p className="p-6 text-center text-sm text-slate-400">No documents yet. Upload one to start asking questions.</p>
        )}
        {selected.size > 0 && (
          <p className="border-b border-slate-100 bg-indigo-50 px-4 py-2 text-xs text-indigo-800">
            Chat limited to {selected.size} selected document{selected.size > 1 ? "s" : ""}.
          </p>
        )}
        <ul>
          {docs.map((d) => {
            const active = d.versions.find((v) => v.is_active);
            const latest = d.versions[0];
            const open = expanded === d.id;
            return (
              <li key={d.id} className="border-b border-slate-100 px-4 py-3">
                <div className="flex items-start gap-2">
                  <input
                    type="checkbox"
                    className="mt-1 accent-indigo-600"
                    checked={selected.has(d.id)}
                    onChange={() => onToggleSelect(d.id)}
                    title="Limit chat to selected documents"
                    disabled={!active}
                  />
                  <div className="min-w-0 flex-1">
                    <button onClick={() => setExpanded(open ? null : d.id)} className="block w-full text-left">
                      <p className="truncate text-sm font-medium" title={d.title}>
                        {d.title}
                      </p>
                      <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
                        {active ? (
                          <span className="rounded bg-indigo-50 px-1.5 py-0.5 font-medium text-indigo-700">
                            v{active.version_no} active
                          </span>
                        ) : (
                          <span className="rounded bg-slate-100 px-1.5 py-0.5">no active version</span>
                        )}
                        {latest && latest !== active && <StatusBadge v={latest} />}
                        {active && latest === active && <StatusBadge v={active} />}
                        <span>
                          {d.versions.length} version{d.versions.length > 1 ? "s" : ""}
                        </span>
                      </div>
                    </button>
                    {latest?.status === "failed" && <p className="mt-1 text-xs text-red-600">{latest.error}</p>}
                  </div>
                </div>

                {open && (
                  <div className="mt-3 space-y-2 pl-6">
                    <div className="flex gap-1">
                      <button
                        className="btn-ghost px-2 py-1 text-xs"
                        onClick={() => {
                          setVersionTarget(d);
                          versionInput.current?.click();
                        }}
                      >
                        Upload new version
                      </button>
                      <button
                        className="btn-ghost px-2 py-1 text-xs text-red-600 hover:bg-red-50 hover:text-red-700"
                        onClick={() =>
                          run(
                            () => api.deleteDocument(d.id),
                            `Permanently delete “${d.title}” and all ${d.versions.length} version(s)? Files, chunks and embeddings are erased. This cannot be undone.`,
                          )
                        }
                      >
                        Delete document
                      </button>
                    </div>
                    <ul className="space-y-1.5">
                      {d.versions.map((v) => (
                        <li key={v.id} className="rounded-md border border-slate-200 bg-white p-2 text-xs">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-medium">
                              v{v.version_no}
                              {v.is_active ? (
                                <span className="ml-1.5 text-indigo-600">active</span>
                              ) : (
                                v.status === "ready" && <span className="ml-1.5 text-slate-400">superseded</span>
                              )}
                            </span>
                            <StatusBadge v={v} />
                          </div>
                          <p className="mt-1 truncate text-slate-500" title={v.filename}>
                            {v.filename} · {formatBytes(v.file_size)}
                            {v.page_count ? ` · ${v.page_count} pages` : ""}
                            {v.status === "ready" ? ` · ${v.chunk_count} chunks` : ""}
                            {v.table_count ? ` · ${v.table_count} tables` : ""}
                          </p>
                          {v.error && <p className="mt-1 text-red-600">{v.error}</p>}
                          <div className="mt-1.5 flex gap-2">
                            <a className="text-indigo-600 hover:underline" href={`/api/versions/${v.id}/file`} target="_blank" rel="noreferrer">
                              Open file
                            </a>
                            {!v.is_active && v.status === "ready" && (
                              <button className="text-indigo-600 hover:underline" onClick={() => run(() => api.activateVersion(v.id))}>
                                Make active
                              </button>
                            )}
                            <button
                              className="text-red-600 hover:underline"
                              onClick={() =>
                                run(
                                  () => api.deleteVersion(v.id),
                                  `Permanently delete version ${v.version_no} of “${d.title}”?${
                                    d.versions.length === 1 ? " It is the only version, so the document is deleted too." : ""
                                  }`,
                                )
                              }
                            >
                              Delete
                            </button>
                          </div>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}
