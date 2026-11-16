"""Backend starter. Search/index functionality is intentionally not yet implemented."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="AeroTrace", description="CS-250 DSA student project")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

@app.get("/api/health")
def health() -> dict[str, str]:
    """Health of the API process, not the future search index."""
    return {"status": "ok", "service": "aerotrace-api"}
