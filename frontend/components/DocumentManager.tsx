"use client";

import { useRef, useState } from "react";
import { api, formatBytes, type Doc, type DocVersion } from "@/lib/api";
import { Icon } from "./Icons";

const ACCEPT = ".pdf,.md,.markdown,.txt,.csv";

const STATUS_STYLE: Record<DocVersion["status"], string> = {
  pending: "bg-hover text-muted",
  processing: "bg-warn-soft text-warn",
  ready: "bg-ok-soft text-ok",
  failed: "bg-bad-soft text-bad",
};

function StatusBadge({ v }: { v: DocVersion }) {
  const busy = v.status === "pending" || v.status === "processing";
  return (
    <span className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs font-medium ${STATUS_STYLE[v.status]}`}>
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
      <div className="border-b border-line p-4">
        <button
          type="button"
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
          className={`w-full cursor-pointer rounded-lg border border-dashed px-3 py-4 text-center text-xs transition ${
            dragging ? "border-accent bg-accent-soft" : "border-subtle bg-surface hover:border-accent"
          }`}
        >
          <span className="flex items-center justify-center gap-2 text-sm font-medium">
            <Icon name="upload" />
            {busy ? "Uploading…" : "Drop files or click to upload"}
          </span>
          <span className="mt-1 block text-subtle">PDF, Markdown, TXT, CSV. Same title = new version.</span>
        </button>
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
              notice.kind === "ok" ? "bg-ok-soft text-ok" : "bg-bad-soft text-bad"
            }`}
          >
            {notice.text}
          </p>
        )}
      </div>

      <div className="flex-1 overflow-y-auto">
        {docs.length === 0 && (
          <p className="p-6 text-center text-sm text-subtle">No documents yet. Upload one to start asking questions.</p>
        )}
        {selected.size > 0 && (
          <p className="border-b border-line bg-accent-soft px-4 py-2 text-xs text-accent">
            Chat limited to {selected.size} selected document{selected.size > 1 ? "s" : ""}.
          </p>
        )}
        <ul>
          {docs.map((d) => {
            const active = d.versions.find((v) => v.is_active);
            const latest = d.versions[0];
            const open = expanded === d.id;
            return (
              <li key={d.id} className="border-b border-line px-4 py-3">
                <div className="flex items-start gap-2">
                  <input
                    type="checkbox"
                    className="mt-1 accent-accent"
                    checked={selected.has(d.id)}
                    onChange={() => onToggleSelect(d.id)}
                    title="Limit chat to selected documents"
                    aria-label={`Limit chat to ${d.title}`}
                    disabled={!active}
                  />
                  <div className="min-w-0 flex-1">
                    <button onClick={() => setExpanded(open ? null : d.id)} aria-expanded={open} className="block w-full cursor-pointer text-left">
                      <p className="flex items-center gap-1 text-sm font-medium" title={d.title}>
                        <span className="min-w-0 flex-1 truncate">{d.title}</span>
                        <Icon name="chevron" className={`size-4 text-subtle transition-transform ${open ? "rotate-90" : ""}`} />
                      </p>
                      <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-muted">
                        {active ? (
                          <span className="rounded bg-accent-soft px-1.5 py-0.5 font-medium text-accent">
                            v{active.version_no} active
                          </span>
                        ) : (
                          <span className="rounded bg-hover px-1.5 py-0.5">no active version</span>
                        )}
                        {latest && latest !== active && <StatusBadge v={latest} />}
                        {active && latest === active && <StatusBadge v={active} />}
                        <span>
                          {d.versions.length} version{d.versions.length > 1 ? "s" : ""}
                        </span>
                      </div>
                    </button>
                    {latest?.status === "failed" && <p className="mt-1 text-xs text-bad">{latest.error}</p>}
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
                        className="btn-ghost px-2 py-1 text-xs text-bad hover:bg-bad-soft hover:text-bad"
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
                        <li key={v.id} className="rounded-md border border-line bg-surface p-2 text-xs">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-medium">
                              v{v.version_no}
                              {v.is_active ? (
                                <span className="ml-1.5 text-accent">active</span>
                              ) : (
                                v.status === "ready" && <span className="ml-1.5 text-subtle">superseded</span>
                              )}
                            </span>
                            <StatusBadge v={v} />
                          </div>
                          <p className="mt-1 truncate text-muted" title={v.filename}>
                            {v.filename} · {formatBytes(v.file_size)}
                            {v.page_count ? ` · ${v.page_count} pages` : ""}
                            {v.status === "ready" ? ` · ${v.chunk_count} chunks` : ""}
                            {v.table_count ? ` · ${v.table_count} tables` : ""}
                          </p>
                          {v.error && <p className="mt-1 text-bad">{v.error}</p>}
                          <div className="mt-1.5 flex gap-2">
                            <a className="text-accent hover:underline" href={`/api/versions/${v.id}/file`} target="_blank" rel="noreferrer">
                              Open file
                            </a>
                            {!v.is_active && v.status === "ready" && (
                              <button className="cursor-pointer text-accent hover:underline" onClick={() => run(() => api.activateVersion(v.id))}>
                                Make active
                              </button>
                            )}
                            <button
                              className="cursor-pointer text-bad hover:underline"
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
