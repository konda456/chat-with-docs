// Tiny renderers: answer text with clickable [n] citations, and chunk content with Markdown tables.
import { Fragment, type ReactNode } from "react";

function inline(text: string, onCite?: (n: number) => void, valid?: Set<number>): ReactNode[] {
  const parts = text.split(/(\[\d+\]|\*\*[^*]+\*\*)/g);
  return parts.map((p, i) => {
    const cite = p.match(/^\[(\d+)\]$/);
    if (cite && onCite && valid?.has(Number(cite[1]))) {
      const n = Number(cite[1]);
      return (
        <button
          key={i}
          onClick={() => onCite(n)}
          className="mx-0.5 inline-flex h-5 min-w-5 items-center justify-center rounded bg-indigo-100 px-1 align-text-top text-[11px] font-semibold text-indigo-700 hover:bg-indigo-600 hover:text-white"
          title={`Show source ${n}`}
        >
          {n}
        </button>
      );
    }
    if (p.startsWith("**") && p.endsWith("**")) return <strong key={i}>{p.slice(2, -2)}</strong>;
    return <Fragment key={i}>{p}</Fragment>;
  });
}

/** Paragraphs + bullet lists + **bold** + clickable citations. */
export function AnswerText({ text, citations, onCite }: { text: string; citations: number[]; onCite: (n: number) => void }) {
  const valid = new Set(citations);
  const blocks: ReactNode[] = [];
  let list: string[] = [];
  const flush = () => {
    if (list.length) {
      blocks.push(
        <ul key={blocks.length} className="my-1 list-disc space-y-1 pl-5">
          {list.map((li, i) => (
            <li key={i}>{inline(li, onCite, valid)}</li>
          ))}
        </ul>,
      );
      list = [];
    }
  };
  for (const line of text.split("\n")) {
    const li = line.match(/^\s*(?:[-*•]|\d+\.)\s+(.*)$/);
    if (li) {
      list.push(li[1]);
      continue;
    }
    flush();
    if (line.trim()) blocks.push(<p key={blocks.length}>{inline(line, onCite, valid)}</p>);
  }
  flush();
  return <div className="space-y-2 leading-relaxed">{blocks}</div>;
}

function cells(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split(/(?<!\\)\|/)
    .map((c) => c.trim().replace(/\\\|/g, "|"));
}

/** Chunk content: Markdown tables become real tables so rows/columns are easy to verify. */
export function ChunkContent({ content, highlight }: { content: string; highlight?: string }) {
  const lines = content.split("\n");
  const out: ReactNode[] = [];
  let i = 0;
  while (i < lines.length) {
    if (lines[i].trim().startsWith("|")) {
      const rows: string[][] = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) {
        if (!/^\|?\s*-{3}/.test(lines[i].trim().replace(/^\|\s*/, ""))) rows.push(cells(lines[i]));
        i++;
      }
      const [head, ...body] = rows;
      out.push(
        <div key={out.length} className="my-2 overflow-x-auto rounded border border-slate-200">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-100">
              <tr>
                {head.map((h, j) => (
                  <th key={j} className="border-b border-slate-200 px-2 py-1 font-semibold">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {body.map((r, k) => (
                <tr key={k} className="odd:bg-white even:bg-slate-50">
                  {r.map((c, j) => (
                    <td key={j} className="border-b border-slate-100 px-2 py-1 align-top">
                      {c}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }
    const line = lines[i];
    if (line.trim()) {
      const isTableTitle = line.startsWith("Table: ");
      out.push(
        <p key={out.length} className={isTableTitle ? "text-xs font-medium text-slate-500" : "whitespace-pre-wrap"}>
          {highlight ? mark(line, highlight) : line}
        </p>,
      );
    }
    i++;
  }
  return <div className="space-y-1.5 text-sm leading-relaxed text-slate-700">{out}</div>;
}

function mark(line: string, q: string): ReactNode {
  const words = q
    .toLowerCase()
    .split(/\W+/)
    .filter((w) => w.length > 3);
  if (!words.length) return line;
  const re = new RegExp(`(${words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
  return line.split(re).map((p, i) =>
    words.includes(p.toLowerCase()) ? (
      <mark key={i} className="rounded bg-amber-100 px-0.5">
        {p}
      </mark>
    ) : (
      <Fragment key={i}>{p}</Fragment>
    ),
  );
}
