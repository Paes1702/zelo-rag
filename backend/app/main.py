from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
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

app.include_router(platform.router)
app.include_router(admin_auth.router)
app.include_router(admin_users.router)
app.include_router(tenants.router)
app.include_router(documents.router)
app.include_router(chat.router)
app.include_router(metrics.router)
app.mount("/static", StaticFiles(directory="app/static", html=True), name="static")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
