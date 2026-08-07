from fastapi import FastAPI

app = FastAPI(title="Zelo RAG Support Platform")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
