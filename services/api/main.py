from fastapi import FastAPI

from services.api.routes import router

app = FastAPI(
    title="ARGUS API",
    description="Agentic Risk & Surveillance Control Plane",
    version="0.2.0",
)

app.include_router(router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "argus"}