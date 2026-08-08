from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.routers import chat, documents, metrics, platform, tenants

app = FastAPI(title="Zelo RAG Support Platform")
app.include_router(platform.router)
app.include_router(tenants.router)
app.include_router(documents.router)
app.include_router(chat.router)
app.include_router(metrics.router)
app.mount("/static", StaticFiles(directory="app/static", html=True), name="static")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
