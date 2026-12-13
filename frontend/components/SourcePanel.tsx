"use client";

import { pageLabel, type Source } from "@/lib/api";
import { ChunkContent } from "./RichText";

export function SourcePanel({ source, question, onClose }: { source: Source; question: string; onClose: () => void }) {
  return (
    <aside className="flex h-full flex-col border-l border-slate-200 bg-white">
      <div className="flex items-start justify-between gap-2 border-b border-slate-200 p-4">
        <div className="min-w-0">
          <p className="text-xs font-medium uppercase tracking-wide text-indigo-600">Source {source.number}</p>
          <h3 className="mt-0.5 truncate font-semibold" title={source.document_title}>
            {source.document_title}
          </h3>
        </div>
        <button className="btn-ghost px-2" onClick={onClose} aria-label="Close source">
          ✕
        </button>
      </div>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 border-b border-slate-200 p-4 text-xs">
        <dt className="text-slate-400">Version</dt>
        <dd>
          v{source.version_no}{" "}
          {source.is_active ? (
            <span className="text-emerald-600">(active)</span>
          ) : (
            <span className="text-amber-600">(superseded since this answer)</span>
          )}
        </dd>
        <dt className="text-slate-400">File</dt>
        <dd className="truncate">{source.filename}</dd>
        {pageLabel(source) && (
          <>
            <dt className="text-slate-400">Page</dt>
            <dd>{pageLabel(source)}</dd>
          </>
        )}
        {source.section && (
          <>
            <dt className="text-slate-400">Section</dt>
            <dd>{source.section}</dd>
          </>
        )}
        <dt className="text-slate-400">Chunk</dt>
        <dd>
          #{source.chunk_index} · {source.kind} · similarity {source.score.toFixed(2)}
        </dd>
      </dl>
      <div className="flex-1 overflow-y-auto p-4">
        <p className="mb-2 text-xs font-medium text-slate-400">Exact excerpt</p>
        <ChunkContent content={source.content} highlight={question} />
      </div>
      <div className="border-t border-slate-200 p-3">
        <a
          className="text-xs text-indigo-600 hover:underline"
          href={`/api/versions/${source.version_id}/file${source.page_start ? `#page=${source.page_start}` : ""}`}
          target="_blank"
          rel="noreferrer"
        >
          Open original file{source.page_start ? ` at page ${source.page_start}` : ""} ↗
        </a>
      </div>
    </aside>
  );
}
