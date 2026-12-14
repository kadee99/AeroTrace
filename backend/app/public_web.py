"""Same-origin public web entry point; optional durable contributor access."""
import logging
import os
from pathlib import Path

from fastapi.staticfiles import StaticFiles

from app.main import create_app
from app.submission_access import SubmissionAccess

logger = logging.getLogger(__name__)
access = None
writer_lock = None
code = os.environ.get("AEROTRACE_SUBMISSION_CODE")
origin = os.environ.get("AEROTRACE_SUBMISSION_ORIGIN")
if code and origin:
    delta = Path(os.environ.get("AEROTRACE_DELTA_DIR", "/state/delta"))
    # Never silently accept ephemeral writes. Mount the actual delta directory.
    if delta.is_mount() and os.access(delta, os.W_OK):
        import fcntl
        writer_lock = (delta / ".writer.lock").open("a+b")
        try:
            fcntl.flock(writer_lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            writer_lock.close()
            raise RuntimeError("Persistent delta is already owned by another writer") from None
        access = SubmissionAccess(code, origin)
    else:
        logger.warning("Contributor access disabled: writable persistent delta mount required")

app = create_app(local_writes=False, submission_access=access)
dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
