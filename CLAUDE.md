# CLAUDE.md

RAG app: Django API (`backend/`) + Next.js UI (`frontend/`). SQLite storage. See README.md for the full design.

## Commands

- `npm run dev` — setup if needed, check `.env`, run Django :8000 + Next.js :3000
- `npm test` — backend pytest (fake LLM/embedder; no key, no network)
- `npm run check` — tests + `tsc --noEmit` + eslint. Run before every commit.
- Backend only: `cd backend && .venv/Scripts/python -m pytest -q` (`bin/python` on macOS/Linux)
- New migration: `cd backend && CWD_FAKE_PROVIDERS=1 .venv/Scripts/python manage.py makemigrations`

## Invariants (never break these)

1. **Tenant isolation.** Every model row has `user`. Look rows up with `Model.objects.for_user(request.user)`, never by id alone. Another user's id must be a 404. Raw SQL must filter `user_id`. New tables get a `user` FK and a cross-user test in `tests/test_isolation.py`.
2. **Active-version filtering.** Retrieval only reads chunks with `is_active=True` and the current `embedding_model`. At most one version per document is active. Change activation only via `documents.services.activate()`, which flips versions and chunks together. A version activates only when `ready`.
3. **Hard delete.** Delete only via `documents.services.delete_document()` / `delete_version()`. They remove rows (FTS via trigger), redact chat answers that cited them, optimize FTS and delete files. Never add soft-delete flags. Never copy chunk text into other tables (citations reference chunks).
4. **Grounding.** No chunk passes the gate → refuse without calling the LLM. An answer with no valid `[n]` citation → refuse. Keep `SYSTEM_PROMPT` rules in `rag/answer.py` in step with this.
5. **Config.** Read env only through `config/env.py` (`CONFIG`). New required vars go in `problems()` and `.env.example`. Never commit `.env`.
6. **Web fetching.** Download user-supplied URLs only via `ingestion.fetch.fetch()`. It blocks private addresses (SSRF) on every redirect. Never use `requests`/`httpx`/`urllib` for them.
7. **Chunk table migrations.** New `Chunk` columns must be nullable with no default. Otherwise Django rebuilds the table on SQLite and drops the `chunk_fts` triggers, which breaks search and hard delete.

## Conventions

- Views stay thin; writes go in `documents/services.py`. Errors return `{"error": "..."}` with a fitting status.
- Ingestion runs in a background thread (sync under tests). It must handle the version being deleted mid-run.
- Frontend calls the API only through `frontend/lib/api.ts` (adds CSRF header). Next.js proxies `/api`; don't add CORS.
- Tests go in `backend/tests/`, using fixtures from `conftest.py` (`alice`, `bob`, `upload`, `ask`). PDFs for tests come from `tests/pdfgen.py`.
- Small, logical commits.
