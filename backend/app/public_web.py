"""Same-origin public web entry point; submissions are always disabled."""
from pathlib import Path

from fastapi.staticfiles import StaticFiles

from app.main import create_app

app = create_app(local_writes=False)
dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
