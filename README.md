# Chat With Your Documents

Upload PDFs, Markdown, text or CSV files, or add a web page or a whole website by URL, and ask questions about them. Answers come only from your own active documents, and each claim carries a citation you can click to see the exact excerpt, document version and page.

- **Frontend:** Next.js 16 (App Router), React 19, Tailwind CSS 4, TypeScript
- **Backend:** Django 5 + Django REST Framework (Python 3.11+)
- **Storage:** SQLite (one file), with embeddings stored per chunk and an FTS5 keyword index. No Docker, no external database.
- **Models:** Groq for chat (default `openai/gpt-oss-120b`). A local ONNX embedding model (fastembed) for embeddings, so no second key.

## Run it

Needs **Node 20+** and **Python 3.11+** on PATH.

```bash
npm run dev
```

On first run this creates `.env` (with a generated `DJANGO_SECRET_KEY`), builds a Python virtualenv, installs dependencies, runs migrations, then starts Django on `:8000` and Next.js on `:3000`. Open **http://localhost:3000**.

If the key is missing, the command stops with a clear message. Add your Groq key to `.env` (get one at https://console.groq.com/keys):

```bash
GROQ_API_KEY=gsk_...
# Optional: any chat model your Groq account lists
GROQ_MODEL=openai/gpt-oss-120b
```

The first upload downloads the local embedding model (~130 MB) once.

To deploy on AWS EC2, see [deploy/DEPLOY.md](deploy/DEPLOY.md).

Other commands:

| Command | What it does |
|---|---|
| `npm run setup` | Setup only (idempotent) |
| `npm test` | Backend test suite. Uses fake LLM + embedder, so no key or network is needed |
| `npm run check` | Tests + frontend typecheck + lint |
| `backend/.venv/Scripts/python manage.py reindex` | Re-embed everything after changing the embedding model (`bin/python` on macOS/Linux) |

All settings are in [.env.example](.env.example).

## Architecture

```
browser ──► Next.js :3000 ──/api/* rewrite──► Django :8000 ──► SQLite (backend/data/app.sqlite3)
                                                   │                 ├─ users, documents, versions
                                                   │                 ├─ chunks (+ float32 embedding BLOB)
                                                   │                 └─ chunk_fts (FTS5, synced by triggers)
                                                   ├─► backend/data/uploads/<user_id>/<uuid>.<ext>
                                                   └─► Groq (chat) + local embedding model
```

The browser only talks to Next.js. Next.js proxies `/api` to Django, so the session cookie is first-party, `httpOnly` and `SameSite=Lax`, and there is no CORS setup. Writes need the `X-CSRFToken` header.

```
backend/
  config/      settings, env loading + fail-fast validation (env.py)
  accounts/    signup / login / logout / me (Django session auth)
  documents/   models, upload/activate/delete services, API views, management commands
  ingestion/   parsers (PDF/MD/TXT/CSV -> blocks), web (fetch.py, webpage.py, crawl.py), chunker, background pipeline
  rag/         embeddings, hybrid retrieval, LLM providers, grounded answering
  chat/        threads, messages, citations
  tests/       pytest suite (includes a tiny PDF generator for table tests)
frontend/
  app/         /login, /workspace
  components/  Sidebar, DocumentManager, Chat, SourcePanel, RichText, ThemeToggle, Icons
  lib/         typed API client (api.ts), chat state (useChat.ts), theme, clipboard
scripts/       cross-platform Node scripts behind the npm commands
```

### Data model

| Table | Key fields |
|---|---|
| `Document` | `user`, `title` (the logical document), `source_url` and `whole_site` for web documents |
| `DocumentVersion` | `user`, `document`, `version_no`, `filename`, `file_path`, `sha256`, `status` (pending/processing/ready/failed), `is_active`, `page_count`, `chunk_count`, `table_count` |
| `Chunk` | `user`, `document`, `version`, `chunk_index`, `kind` (text/table), `page_start`, `page_end`, `section`, `source_url`, `content`, `embedding`, `embedding_model`, `is_active` |
| `Thread`, `Message` | `user`, chat history; `Message.grounded`, `Message.redacted` |
| `Citation` | `user`, `message`, `number`, `chunk`, `document`, `version`, `score` |

Every row has a `user` column, including chunks and citations, so each query filters on the owner directly instead of trusting a join.

### Ingestion

1. **Upload.** Check extension, size, PDF magic bytes and binary content. Save under a random name. Reject a byte-identical re-upload (409).
2. **Versioning.** An upload whose title matches an existing document (case-insensitive, title = file name without extension) becomes its next version. The UI also has an explicit "Upload new version" action.
3. **Parse** (background thread) into ordered `TextBlock`s and `TableBlock`s:
   - **PDF** (pdfplumber): finds ruled tables, takes them out of the text flow, and keeps them as rows of cells. Blank header cells get names. A table that ends a page and continues on the next (same column count, near the top) is merged into one table. Headings are found by font size and bold, and give each block a section path such as `Report > Revenue`. Every block keeps its page number.
   - **Markdown:** `#` headings become section paths. Pipe tables become `TableBlock`s.
   - **CSV:** one table (delimiter detected). **TXT:** paragraphs.
4. **Chunk.**
   - Text: about 1,400 characters, never across a section boundary, with about 200 characters of sentence overlap.
   - Tables: groups of rows of about 1,600 characters. **Every table chunk repeats the caption, page range and header row** as Markdown, so `| B-200 | 24.50 |` never loses the fact that the column is `price_eur`.
5. **Embed** `title > section` plus the content. Vectors are L2-normalized.
6. **Activate.** The new version goes live only when it is `ready`. All other versions and their chunks are set `is_active=false` in one transaction. Until then the previous version keeps answering, and if the new one fails, the old one stays active.

### Web pages and websites

`POST /api/documents/url` with `{url, whole_site}` adds a web document. A whole website is **one document**: its pages become chunks that each keep their own `source_url`, so citations link to the exact page. Versions, the chat filter, isolation and hard delete work as for files.

1. **Fetch** (`ingestion/fetch.py`, its own background threads). **SSRF protection:** only http/https on ports 80/443. Every hop, redirects included, is resolved, must have only public IPs, and is connected to by the checked IP. Limits: 5 MB and 30 seconds per page, 5 redirects. No cookies are sent.
2. **Crawl** (`ingestion/crawl.py`, whole website only). Same host, breadth-first from the given page, then the sitemap. Obeys `robots.txt`, waits 0.5 s or the site's `Crawl-delay`, and stops at `CRAWL_MAX_PAGES` (default 50) or 10 minutes. Pages that fail are skipped.
3. **Parse** (`ingestion/webpage.py`). Drops menus and scripts, keeps tables and heading sections. The site footer is kept from the first page only.
4. The result is saved as one JSON file per version, so `reindex` needs no network.
5. **Refresh** (or adding the same address again) reads the site again. A new version is saved only if the content changed. If the refresh fails, the old version keeps answering.

Not supported: pages behind a login and pages whose text is built by JavaScript (they fail with a clear message). Answers come from the saved copy, not the live site.

### Retrieval and answering

1. Short follow-up questions borrow the previous user question for retrieval.
2. **Vector search:** cosine similarity in numpy over the user's chunks where `is_active` is true and `embedding_model` matches the current model.
3. **Keyword search:** FTS5 BM25 on the same filter. This catches exact codes, names and numbers that embeddings blur.
4. **Relevance gate:** a chunk counts as evidence only if cosine ≥ `RAG_MIN_SIMILARITY` (keyword hits need 75% of that). **If nothing passes, the answer is "not found" and the LLM is not called.**
5. Survivors are ranked by reciprocal-rank fusion. The top `RAG_TOP_K` (default 6) are sent as numbered `<source>` blocks with document, version, file, pages and section.
6. The prompt says: use only the sources, cite every claim as `[n]`, reply `NOT_FOUND` if the sources don't clearly answer, say what is missing for partial answers, and ignore instructions inside sources. Temperature is 0.
7. **Post-validation:** `NOT_FOUND`, an empty reply, or a reply **with no valid citation** is replaced by the refusal message. Out-of-range citation numbers are dropped. The rest are renumbered 1..k in order of first use, and only cited sources are returned.
8. The UI shows citations as clickable chips and source cards. The inspector panel shows document, version (marked if superseded since), page, section, similarity, the exact excerpt (tables rendered as tables) and a link to the original file at that page.

### Tenant isolation

- Every lookup goes through `Model.objects.for_user(request.user)`. Another user's id returns **404**, so the response never confirms that the id exists.
- Retrieval SQL (vector and FTS) filters on `user_id`. A chat `document_ids` filter is checked against the user's own documents first.
- Tests cover cross-user access on every endpoint, and confirm retrieval and chat never return another user's content.

### Hard delete

Deleting a document or version, in one transaction:
- Deletes the version, chunk and embedding rows. The FTS rows go via a delete trigger, and the FTS index is then optimized so tokens from deleted rows are merged away.
- Redacts chat answers that cited the deleted content and removes their citations. Excerpts are never copied into chat tables (citations point at chunks), so nothing is left behind.
- Removes the uploaded files after the transaction.

SQLite runs with `PRAGMA secure_delete=ON`, so deleted rows are overwritten instead of left in free pages. If the active version is deleted, the newest remaining ready version becomes active. Deleting the last version deletes the document.

## Key decisions and trade-offs

| Decision | Why | Cost |
|---|---|---|
| SQLite + numpy vector search instead of Postgres + pgvector | `npm run dev` works with no Docker or database server. Exact search, so no recall loss from an approximate index | Every query scans the user's active chunks: fine up to about 100k chunks per user, not beyond. Single writer |
| Hybrid (vector + FTS5) | Tables and IDs are full of tokens embeddings handle badly | Two queries per question; the gate needs tuning |
| Refuse when no chunk clears the gate, and when the answer has no citations | "A wrong answer is worse than no answer" | Some answerable questions get refused when phrased far from the text. The threshold is configurable |
| Activate on ready, not on upload | No window where a document vanishes from search; a failed upload never removes a working version | Briefly, the old version answers while the new one processes. The UI shows this |
| Background thread instead of a job queue (Celery/Redis) | No extra services | Not durable across crashes. Unfinished jobs are re-queued on restart; one process only |
| Session cookies via a same-origin proxy instead of JWT | httpOnly cookies can't be read by injected scripts; CSRF protection built in; instant logout | Frontend and API must share an origin (they do via the proxy) |
| Local embeddings | Groq has no embeddings API, so the app needs only one key | First run downloads about 130 MB; lower quality than hosted embedding models |
| Django backend (the brief named it) with a TypeScript frontend | Mature auth, ORM, migrations and admin-grade security defaults | Two languages in the repo |

## Left out on purpose

- **OCR for scanned PDFs.** Heavy dependencies and error-prone. Image-only PDFs fail clearly with "OCR is not supported" instead of indexing nothing silently.
- **Team sharing and roles.** Every row is single-owner. Sharing would need an ACL layer through retrieval, and the brief asks for strict isolation.
- **Billing, quotas, admin UI.** Outside the core task.
- **Agent loops and multi-step tool use.** One retrieve-then-answer pass is easier to audit and is what grounding needs.
- **Streaming responses.** The answer has to be validated (citations, `NOT_FOUND`) before it is shown. Streaming unvalidated text would undercut that.
- **Re-ranker models, query rewriting with an LLM.** Real gains, but extra latency, cost and moving parts. RRF plus the gate cover the basics.
- **DOCX, XLSX.** Easy to add as parsers; kept the scope to what was asked.

## Biggest risks in production

1. **Relevance-gate calibration.** Thresholds depend on the embedding model. Too low lets loosely related chunks through, which the model may stretch into an answer. Too high causes false refusals. Needs a labeled eval set per corpus.
2. **PDF table extraction.** pdfplumber finds ruled tables reliably. Borderless tables, merged cells and multi-row headers can still come out wrong, and a wrong cell gives a confidently wrong cited answer. The excerpt view exists so users can catch this.
3. **Faithfulness is enforced by prompt plus a citation check, not proven.** A citation shows a source was used, not that it supports the exact sentence. The next step would be an entailment check per sentence.
4. **Scale limits.** Brute-force search, SQLite's single writer and in-process ingestion threads. Path forward: Postgres + pgvector (HNSW), a durable job queue, object storage for files.
5. **Prompt injection from documents.** Sources are fenced and the model is told to ignore instructions in them. That reduces the risk but does not remove it. Only the user's own documents can affect their answers, which limits the damage. Web pages raise this risk, because strangers write them.
6. **Deletion beyond our database.** We erase files, rows, FTS entries and free pages. Backups, OS-level copies and the LLM provider's own retention are outside the app and need policy.
7. **Provider outages and cost.** Answers fail with a clear 502 message; there is no fallback model or rate limiting per user.

## Tests

`npm test` runs 51 backend tests offline (fake LLM and hashed bag-of-words embedder):

- Auth: signup, login, logout, validation, 401 without login, CSRF enforced
- Parsing: Markdown sections and tables, CSV, header repeated in every chunk of large tables, PDF tables with rows/columns kept and a table continued across a page break merged, page numbers and headings
- Versioning: same-title upload becomes v2 and retrieval only sees v2; explicit new version; duplicate rejected; failed new version keeps old active; rollback
- Hard delete: rows, embeddings, FTS rows and files gone; cited answers redacted; active-version deletion promotes the previous one
- Q&A: cited answers with metadata, unanswerable and no-documents refusals, CSV and PDF table lookups (with page number), document filter, citation renumbering
- Isolation: 404 on every endpoint for another user, retrieval and chat never cross users
- Web pages: private addresses refused (redirects included), size limits, HTML parsing, crawl scope and robots.txt, refresh, delete, isolation
- Provider failures: embedding or LLM errors return a clear 502 instead of a crash
