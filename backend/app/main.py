from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.routers import admin_auth, admin_users, chat, documents, metrics, platform, tenants

app = FastAPI(title="Zelo RAG Support Platform")

# The chat widget is embedded on each tenant's own website, so every widget
# request is cross-origin and its custom `x-api-key` header triggers a CORS
# preflight. `public_key` is a bearer credential in a custom header, not a
# cookie, so `allow_credentials=False` with a wildcard origin is safe here: a
# browser will not attach ambient credentials, and each endpoint is
# independently gated by its API key regardless of the requesting origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "x-api-key", "x-master-key"],
)

# Static assets (CSS/JS/HTML) have no build step and are actively iterated
# on — browsers' default heuristic caching for these has repeatedly served
# stale files after a deploy. `no-store` trades a little bandwidth for
# always reflecting what's actually on disk, which matters far more for a
# self-hosted admin panel a handful of people load occasionally than the
# perf cost of a bundler-free static file.
@app.middleware("http")
async def no_cache_for_static(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/static/") or request.url.path in ("/admin", "/chat"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(platform.router)
app.include_router(admin_auth.router)
app.include_router(admin_users.router)
app.include_router(tenants.router)
app.include_router(documents.router)
app.include_router(chat.router)
app.include_router(metrics.router)
app.mount("/static", StaticFiles(directory="app/static", html=True), name="static")


# Clean, memorable entry points for the two human-facing pages — served
# directly (not a redirect) so the URL bar keeps showing /admin or /chat
# rather than bouncing to the underlying /static/... path. The pages
# themselves still reference their JS/CSS via absolute /static/... paths,
# so nothing else needs to change for these to work.
@app.get("/admin")
async def admin_panel() -> FileResponse:
    return FileResponse("app/static/admin/index.html")


@app.get("/chat")
async def chat_page() -> FileResponse:
    return FileResponse("app/static/chat/index.html")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
