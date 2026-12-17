"use client";

import { pageLabel, shortUrl, type Source } from "@/lib/api";
import { Icon } from "./Icons";
import { ChunkContent } from "./RichText";

export function SourcePanel({ source, question, onClose }: { source: Source; question: string; onClose: () => void }) {
  return (
    <aside className="flex h-full flex-col border-l border-line bg-surface">
      <div className="flex items-start justify-between gap-2 border-b border-line p-4">
        <div className="min-w-0">
          <p className="text-xs font-medium text-accent">Source {source.number}</p>
          <h3 className="mt-0.5 truncate font-semibold" title={source.document_title}>
            {source.document_title}
          </h3>
        </div>
        <button className="btn-icon" onClick={onClose} aria-label="Close source">
          <Icon name="close" />
        </button>
      </div>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 border-b border-line p-4 text-xs">
        <dt className="text-subtle">Version</dt>
        <dd>
          v{source.version_no}{" "}
          {source.is_active ? (
            <span className="text-ok">(active)</span>
          ) : (
            <span className="text-warn">(superseded since this answer)</span>
          )}
        </dd>
        <dt className="text-subtle">{source.source_url ? "Web page" : "File"}</dt>
        <dd className="truncate" title={source.source_url || source.filename}>
          {source.source_url ? shortUrl(source.source_url) : source.filename}
        </dd>
        {pageLabel(source) && (
          <>
            <dt className="text-subtle">Page</dt>
            <dd>{pageLabel(source)}</dd>
          </>
        )}
        {source.section && (
          <>
            <dt className="text-subtle">Section</dt>
            <dd>{source.section}</dd>
          </>
        )}
        <dt className="text-subtle">Chunk</dt>
        <dd>
          #{source.chunk_index} · {source.kind} · similarity {source.score.toFixed(2)}
        </dd>
      </dl>
      <div className="flex-1 overflow-y-auto p-4">
        <p className="mb-2 text-xs font-medium text-subtle">Exact excerpt</p>
        <ChunkContent content={source.content} highlight={question} />
      </div>
      <div className="border-t border-line px-4 py-3">
        <a
          className="inline-flex items-center gap-1.5 text-sm text-accent hover:underline"
          href={
            source.source_url ||
            `/api/versions/${source.version_id}/file${source.page_start ? `#page=${source.page_start}` : ""}`
          }
          target="_blank"
          rel="noreferrer"
        >
          {source.source_url
            ? "Open web page"
            : `Open original file${source.page_start ? ` at page ${source.page_start}` : ""}`}
          <Icon name="external" className="size-3.5" />
        </a>
      </div>
    </aside>
  );
}
