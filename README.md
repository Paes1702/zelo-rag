# Zelo — self-hosted multi-tenant RAG support chatbot platform

Zelo is a self-hosted, 100%-local RAG (retrieval-augmented generation) support
chatbot platform. No paid AI APIs are involved: the LLM and the embedding
model both run locally via [Ollama](https://ollama.com). Each customer
("tenant") gets an isolated knowledge base, an embeddable chat widget, and a
lightweight admin panel for managing documents. Everything runs with
`docker compose up`.

## Architecture

```
                         ┌─────────────────────────┐
        HTTPS/API-Key    │        FastAPI            │
   ┌────────────────────▶│       (backend)           │
   │  widget.js (chat)   │                            │
   │  admin (upload docs)│  routers/ services/        │
   └────────────────────▶│  repositories/ providers/  │
                          └─────┬──────────┬───────────┘
                                │          │
                    ┌───────────┘          └───────────┐
                    ▼                                   ▼
         ┌──────────────────────┐             ┌──────────────────────┐
         │       Qdrant          │             │      PostgreSQL       │
         │ 1 collection/tenant   │             │ tenants, documents,   │
         │ tenant_<id>           │             │ conversations,        │
         └──────────────────────┘             │ messages               │
                    ▲                          └──────────────────────┘
                    │ embeddings
                    ▼
         ┌──────────────────────┐
         │        Ollama          │  (GPU by default)
         │  llama3.1:8b (chat)    │
         │  nomic-embed-text      │  ← accessed via LLMProvider /
         └──────────────────────┘     EmbeddingProvider abstractions
```

Only the FastAPI `backend` service publishes a port to the host
(`8000:8000` in `docker-compose.yml`). Postgres, Qdrant and Ollama are only
reachable on the internal Docker network — reducing attack surface, since
neither the vector store nor the model runtime needs to be exposed.

The backend is organized as `routers/` (HTTP layer) → `services/` (business
logic: ingestion pipeline, RAG pipeline, metrics) → `repositories/` (Postgres
access via SQLAlchemy) → `providers/` (swappable abstractions for the LLM,
embedding model and vector store — see `backend/app/providers/{llm,embeddings,vectorstore}/base.py`).
The initial implementations are `OllamaProvider`, `OllamaEmbeddings` and
`QdrantStore`; swapping in a different backend (e.g. vLLM, a hosted vector
DB) means writing a new class against the same interface, not touching
business logic.

## Key design decisions

### One Qdrant collection per tenant

Each tenant gets its own Qdrant collection, named `tenant_<tenant_id>`,
rather than a single shared collection filtered by a `tenant_id` metadata
field on every query.

The reason is that cross-tenant data leakage is a critical failure mode that
needs to be **structurally** impossible, not merely prevented by everyone
remembering to apply a filter correctly. With a shared collection, isolation
depends on every current and future endpoint, debug script, or refactor
never forgetting to filter by tenant — a single missed filter leaks one
customer's support data into another's chat responses, and that's exactly
the kind of bug that only surfaces in production. With one collection per
tenant, a query against tenant A's collection is *physically* incapable of
returning tenant B's vectors. The tradeoff is collection-management overhead
at tenant onboarding/offboarding, which is acceptable at the target scale
(dozens to a few hundred tenants, not millions).

### One public API key + per-person admin accounts (not a second shared key)

Using a single shared credential for both the chat widget and admin actions
would be a real security hole: the widget runs in the browser of anyone
visiting a tenant's website, so its key is visible in `widget.js`/the network
tab and can be extracted by anyone. If that same credential also worked
against admin endpoints, any site visitor could delete documents or read
another tenant's metrics.

So a tenant has exactly one long-lived secret, its `public_key`, generated at
onboarding and stored **hashed** (argon2) in the `tenants` table, never in
plaintext:

- `public_key` — embedded in `widget.js`, authenticates **only** `POST
  /chat`. Safe to expose to site visitors; the worst case if it leaks is
  chat abuse, which rate limiting mitigates.

Admin access (document upload/management, tenant configuration, other
admins, metrics) uses a completely different mechanism: per-person
e-mail/password accounts (`admin_users`) and server-side sessions
(`admin_sessions`, an `httpOnly` `zelo_session` cookie), not a shared secret
at all — see [Creating a tenant](#creating-a-tenant) below. Every admin of a
tenant has equal permissions; any admin can create, remove, or reset the
password of another admin of the same company via `/admin/users`.

### GPU by default in Ollama

The `ollama` service in `docker-compose.yml` reserves an NVIDIA GPU via
`deploy.resources.reservations.devices`, since the intended deployment
target has a dedicated GPU. See [Running on CPU only](#running-on-cpu-only)
below for how to disable this for local/dev use on a machine without a GPU.

### In-memory rate limiting (not Redis)

Rate limiting is per-API-key, implemented as an in-memory token bucket per
backend process (`backend/app/rate_limit.py`), which is sufficient for the
single backend replica this MVP runs. **This does not coordinate across
multiple backend replicas** — if you scale the backend horizontally, each
replica enforces its own independent limit, so the effective rate limit
becomes `limit × replica_count`. Redis-backed rate limiting is the natural
upgrade path if/when multiple replicas are introduced; it isn't included now
because there's no current need for it (YAGNI).

### Anti-hallucination fallback

Each tenant has a configurable `min_score` similarity threshold. If none of
the chunks retrieved for a question clears that threshold, the backend
returns the tenant's configured `fallback_message` directly, **without
calling the LLM at all** — avoiding both hallucinated answers and wasted
inference cost on questions the knowledge base can't answer.

### Widget, admin panel and chat page: vanilla JS, served by the backend itself

The chat widget (`backend/app/static/widget.js`), the standalone chat page
(`backend/app/static/chat/`) and the admin panel
(`backend/app/static/admin/`) are all plain HTML/JS with no build step,
served as static files directly by FastAPI (`StaticFiles`, mounted at
`/static`; `/admin` and `/chat` also serve the admin panel and chat page
respectively at cleaner URLs). There's no separate frontend container or
nginx — this keeps `docker compose up` minimal and keeps the widget
genuinely embeddable via a single `<script>` tag, which is the primary use
case.

The admin panel and chat page share a small design system —
`backend/app/static/shared.css` (layout, components, CSS custom properties)
and `backend/app/static/theme.js` (light/dark mode, toggled from the admin
panel's Configurações do bot section and persisted per browser) — so both
surfaces look and behave consistently.

## How to run

```bash
cp .env.example .env
# edit .env and set MASTER_API_KEY to a real random secret
docker compose up --build
```

This starts four services: `postgres`, `qdrant`, `ollama` and `backend`. The
backend is reachable at `http://localhost:8000`.

`.env.example` (copy to `.env` and adjust as needed):

```
DATABASE_URL=postgresql+asyncpg://zelo:zelo@postgres:5432/zelo
QDRANT_URL=http://qdrant:6333
OLLAMA_BASE_URL=http://ollama:11434
OLLAMA_CHAT_MODEL=llama3.1:8b
OLLAMA_EMBEDDING_MODEL=nomic-embed-text
EMBEDDING_DIM=768
MASTER_API_KEY=change-me-to-a-random-secret
# Set to true if TLS terminates in front of the backend (marks the session
# cookie Secure). Leave false for plain-HTTP local/on-prem installs.
SESSION_COOKIE_SECURE=false
```

`EMBEDDING_DIM` must match the output dimension of `OLLAMA_EMBEDDING_MODEL`
(768 for the default `nomic-embed-text`) — see
[Changing the LLM / embedding model](#changing-the-llm--embedding-model).

`MASTER_API_KEY` is the only value you must change before running for real —
it's the credential that authorizes creating new tenants via `POST
/platform/tenants` (see below). Leaving it at the default is fine for local
experimentation only.

### Running migrations

**Migrations run automatically.** The backend container's entrypoint
(`backend/entrypoint.sh`) executes `alembic upgrade head` before starting
uvicorn, so `docker compose up` produces a working stack with no manual step,
and pulling a change that adds a migration applies it on the next restart. If a
migration fails the container exits rather than serving against a stale schema.

To run migrations by hand anyway — for example to inspect or roll back a
schema change — the Alembic CLI is available inside the container:

```bash
docker compose exec backend alembic upgrade head
docker compose exec backend alembic current
docker compose exec backend alembic downgrade -1
```

The migrations create the four application tables (`tenants`, `documents`,
`conversations`, `messages`) in Postgres.

> ### ⚠️ Upgrading an existing install past migration `0004`
>
> Migration `0004` drops `tenants.admin_key_hash`/`admin_key_lookup` with no
> backfill — it can't create `admin_users` rows for tenants that were created
> under the old shared `admin_key` flow, because the platform never stored
> that key in plaintext to migrate. If you have any tenants created before
> this app version (including this repo's own demo tenant from
> `scripts.seed_demo_tenant`, if you'd already run it), running `alembic
> upgrade head` leaves them with **no way to create an admin account**:
> `POST /platform/tenants` only creates *new* tenants, `POST /admin/users`
> requires an existing session, and `alembic downgrade 0004` doesn't help
> either (the old columns come back, but empty).
>
> Run `scripts/create_admin.py` once per pre-existing tenant — before or
> after applying migration `0004`, either order works — to give it its first
> admin account:
>
> ```bash
> docker compose exec backend python -m scripts.create_admin \
>   --tenant <tenant-id-or-name> --email admin@example.com
> ```
>
> Omit `--password` to be prompted interactively (recommended, so it doesn't
> end up in shell history). New installs with no pre-existing tenants are
> unaffected and can ignore this.

### Running on CPU only

By default the `ollama` service in `docker-compose.yml` requests an NVIDIA
GPU via a `deploy:` block:

```yaml
  ollama:
    ...
    # GPU reservation — remove this whole `deploy:` block to run on CPU only.
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: all
              capabilities: [gpu]
```

To run on a machine without a GPU (e.g. for local development), delete that
`deploy:` block entirely and re-run `docker compose up --build`. Ollama will
fall back to CPU inference — functionally correct, just significantly
slower for the chat model in particular.

**Real measured numbers**, on an Intel Core i5-11400F @ 2.60GHz (6 cores, no
GPU access), querying Ollama directly (short, single-turn PT-BR answers,
`temperature=0.2`):

| Model | Cold start (first request after container start) | Warm (subsequent requests) |
|---|---|---|
| `llama3.1:8b` (default) | 60s+ — **exceeded the backend's internal 60s HTTP client timeout** in testing, returning an error to the caller even though Ollama eventually finished generating in the background | ~11s for a ~46-token answer (~4 tokens/sec) |
| `llama3.2:3b` (light preset) | ~9s | ~5s for a ~40-token answer (~8 tokens/sec) |

The practical takeaway: on CPU-only hardware, `llama3.1:8b`'s cold start is a
real, reproducible failure mode — the very first message an end-user sends
after a container restart can come back as an error, not just "slow." Two
mitigations, either works:

- Prefer the `llama3.2:3b` preset for CPU-only installs (both its cold start
  and its per-message latency stay comfortably inside the timeout), or
- If you need `llama3.1:8b` specifically, warm it right after `docker
  compose up` with one throwaway request directly to Ollama (`curl
  http://ollama:11434/api/generate -d '{"model":"llama3.1:8b","prompt":"oi"}'`
  from inside the Docker network) before pointing real users at it.

## Creating a tenant

There are two ways to create a tenant. There is no tenant-management UI in
this MVP by design — tenant creation is an operator/platform-owner action,
not something exposed in the admin panel.

**Option A — via the platform API**, using the `POST /platform/tenants`
request from `requests/zelo.http` (requires the `x-master-key` header set to
your `MASTER_API_KEY`):

```http
POST http://localhost:8000/platform/tenants
Content-Type: application/json
x-master-key: <your MASTER_API_KEY>

{
  "name": "Empresa Demo",
  "admin_email": "dono@empresademo.com",
  "admin_password": "escolha-uma-senha-forte"
}
```

The response contains `tenant_id`, `public_key` (`pub_...`, embedded in the
widget) and `admin_email`. The admin logs in at `/admin` (also reachable at
the underlying `/static/admin/index.html` path) with that e-mail and the
password given above — there is no separate admin key. Once logged in, that
admin can create additional admin accounts for the same company from the
"Administradores" section of the panel; every admin of a tenant has the same
permissions.

**Option B — the seed script**, which creates a demo tenant *and* ingests a
sample FAQ document in one step, useful for trying out the whole pipeline
without manually uploading anything:

```bash
docker compose exec backend python -m scripts.seed_demo_tenant
```

This prints the demo tenant's `tenant_id`, `public_key`, and the demo
admin's login e-mail/password (`admin@demo.zelo` / `trocar-esta-senha`) to
stdout.

## Uploading documents

Once logged in as an admin (`POST /admin/login` sets the `zelo_session`
cookie — see [Creating a tenant](#creating-a-tenant) above), that same
session covers document requests too:

```http
POST http://localhost:8000/documents
Content-Type: multipart/form-data; boundary=boundary

--boundary
Content-Disposition: form-data; name="file"; filename="faq.txt"
Content-Type: text/plain

Como resetar sua senha: acesse configuracoes > seguranca.
--boundary--
```

See `requests/zelo.http` for the full set of example requests (`GET
/documents` to list, `DELETE /documents/{id}` to remove, `POST
/documents/{id}/reindex` to re-run the ingestion pipeline on new content for
an existing document). Upload triggers text extraction (plain text, PDF via
`pypdf`, `.docx` via `python-docx`), chunking with per-tenant configurable
size/overlap, embedding, and upsert into that tenant's Qdrant collection —
all synchronously in the request.

### Document relevance filtering

If a tenant sets a "bot scope" (in the admin panel's config page, or via
`PATCH /tenants/me` with `{"bot_scope": "..."}`) — a free-text description of
what the assistant is meant to help with — every upload is checked against it
before indexing. The tenant's own LLM judges whether the document is on-topic;
a document judged completely unrelated is rejected with a 400 and the reason.
Leaving `bot_scope` empty (the default) disables this check entirely.

## Integrating the widget

Add this to any page on the tenant's website:

```html
<script src="http://localhost:8000/static/widget.js"></script>
<script>
  Zelo.createWidget({
    apiBaseUrl: "http://localhost:8000",
    publicKey: "pub_xxxxx",
  });
</script>
```

Use the tenant's `public_key` here — never an admin login credential, since
this code runs in every visitor's browser. The widget renders a small chat box,
streams the assistant's answer via Server-Sent Events, and shows the
retrieved source chunks alongside the response.

## Opening the admin panel

`http://localhost:8000/admin` (also reachable at the underlying
`http://localhost:8000/static/admin/index.html` path) is the admin panel.
Log in with an admin's e-mail/password (`POST /admin/login` under the hood,
via an `httpOnly` session cookie that slides on activity — see [Creating a
tenant](#creating-a-tenant) above), then use the sidebar to manage
Documentos (upload/reindex/remove), Configurações do bot (identity, model,
retrieval tuning, light/dark theme), Métricas, and Administradores (add,
remove, or reset another admin's password). Every admin action is also
reachable directly via the API — see `requests/zelo.http` for the full set
of example requests, useful for scripting or debugging.

## Opening the chat page

`http://localhost:8000/chat?key=pub_xxxxx&name=Assistente` (also reachable
at `http://localhost:8000/static/chat/index.html?key=pub_xxxxx&name=Assistente`)
is a standalone full-page chat UI for a tenant, useful for testing or for
linking end-users directly to the assistant without embedding the widget.
`key` is the tenant's `public_key` (required); `name` sets the assistant's
display name (optional, defaults to "Assistente").

## Changing the LLM / embedding model

Two ways to change models:

- **Platform-wide default**: edit `OLLAMA_CHAT_MODEL` and/or
  `OLLAMA_EMBEDDING_MODEL` in `.env`, then re-run
  `docker compose up -d ollama` so the entrypoint script
  (`ollama/entrypoint.sh`) pulls the newly-configured model if it isn't
  already present locally.
- **Per-tenant override**: `PATCH /tenants/me` (as a logged-in admin — see
  [Creating a tenant](#creating-a-tenant) above) accepts an `llm_model` field
  to override the chat model for just that tenant, without changing the
  platform default. See `requests/zelo.http`'s `### Update tenant config`
  example.

The admin panel's config page offers two curated chat-model presets —
`llama3.1:8b` ("Padrão — recomendado com GPU") and `llama3.2:3b` ("Leve —
recomendado sem GPU/CPU") — plus a free-text field for any other model. Note
that selecting a model not yet pulled into the `ollama_data` volume requires
running `docker compose exec ollama ollama pull <model>` once before it will
work.

`ollama/entrypoint.sh` runs `ollama serve`, waits for it to become ready,
then pulls `$OLLAMA_CHAT_MODEL` and `$OLLAMA_EMBEDDING_MODEL` if they aren't
already present in the `ollama_data` volume — this runs automatically on
every `ollama` container start, so pulling a newly-configured model is just
a matter of restarting that one service.

> ### ⚠️ Changing the embedding model requires two extra steps
>
> Swapping `OLLAMA_EMBEDDING_MODEL` for a model with a **different output
> dimension** is not a drop-in change. `nomic-embed-text` emits 768-dimensional
> vectors; `mxbai-embed-large`, for example, emits 1024. That number is baked
> into each tenant's Qdrant collection when the collection is created, and a
> collection's vector size **cannot be altered in place**. If you change the
> model without doing the following, every upsert fails with a confusing
> dimension-mismatch error:
>
> 1. **Set `EMBEDDING_DIM` in `.env`** to the new model's output dimension
>    (it defaults to `768`, and is read by
>    `backend/app/services/ingestion_service.py`). Getting this wrong is the
>    single most common cause of that dimension-mismatch error.
> 2. **Drop and reindex every tenant's collection.** Existing vectors were
>    produced by the old model and are neither the right size nor comparable to
>    the new model's vectors, so they must be regenerated — delete each
>    `tenant_<tenant_id>` collection in Qdrant, then re-upload each tenant's
>    documents (or `POST /documents/{id}/reindex` each one) so the pipeline
>    recreates the collection at the new dimension.
>
> Changing only the **chat** model (`OLLAMA_CHAT_MODEL`, or a per-tenant
> `llm_model`) has none of these consequences — nothing is stored in Qdrant for
> it.

## Known limitation: rate limiting is not distributed

Rate limiting (`backend/app/rate_limit.py`) is an in-memory, per-process
token bucket keyed by API key. It works correctly for the single backend
replica this MVP is designed to run as. It does **not** coordinate across
multiple backend replicas — if you horizontally scale `backend`, each
replica tracks its own independent counters, so the effective per-key limit
becomes `configured_limit × number_of_replicas`. This is a known, accepted
gap for the current target scale; a Redis-backed limiter is the intended
upgrade path if/when multiple replicas become necessary.

## Running the backend test suite

```bash
cd backend
pytest tests/ -v
```

## Project layout

```
zelo-rag/
├── docker-compose.yml
├── .env.example
├── README.md
├── backend/
│   ├── Dockerfile
│   ├── entrypoint.sh                # runs `alembic upgrade head`, then uvicorn
│   ├── pyproject.toml
│   ├── alembic/                    # migrations (alembic upgrade head)
│   ├── app/
│   │   ├── main.py                 # FastAPI app, router + static mounting
│   │   ├── config.py               # settings via pydantic-settings
│   │   ├── deps.py                 # auth (API key/master key), DI wiring
│   │   ├── routers/                # chat.py, documents.py, tenants.py, platform.py,
│   │   │                           # metrics.py, admin_auth.py, admin_users.py
│   │   ├── services/                # ingestion_service.py, rag_service.py, metrics_service.py
│   │   ├── repositories/            # Postgres access (SQLAlchemy)
│   │   ├── providers/               # swappable LLM / embedding / vector store abstractions
│   │   ├── models/                  # SQLAlchemy models
│   │   ├── schemas/                 # Pydantic request/response models
│   │   └── static/                  # widget.js, shared.css, theme.js, logo.svg,
│   │       ├── admin/                # api.js, app.js, documents.js, config.js,
│   │       │                        # metrics.js, admins.js, index.html
│   │       └── chat/                 # index.html, chat.js (standalone chat page)
│   ├── scripts/
│   │   └── seed_demo_tenant.py
│   └── tests/
├── ollama/
│   └── entrypoint.sh                # ollama serve + pulls configured models on boot
└── requests/
    └── zelo.http                    # example requests (create tenant, upload doc, chat, ...)
```

## Out of scope for this MVP

- A backoffice UI for the platform owner to create/manage tenants (tenant
  creation is via the master-key-protected `POST /platform/tenants`
  endpoint or the seed script, documented above).
- Differentiated admin roles (owner vs. member) — every admin of a tenant has
  equal permissions.
- Password reset via e-mail (no SMTP infrastructure in this project) —
  mitigated by any admin resetting another admin's password directly via
  `POST /admin/users/{id}/reset-password`.
- Distributed rate limiting across multiple backend replicas (see
  [Known limitation](#known-limitation-rate-limiting-is-not-distributed)
  above).
- Simultaneous multi-language support (the system defaults to PT-BR and is
  configurable per tenant, not dynamically multi-language).
