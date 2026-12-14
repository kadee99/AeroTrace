# Public read-only container

The image packages the production frontend and FastAPI on one origin. It does
not embed or publish the ASRS dataset, generated indexes, vectors or credentials.
The public entry point **always** disables writes, independent of the environment
flag. Use the existing loopback-only local demo for the professor's ingestion
test. A container image is not a deployed service.

## Build and local smoke test

From the repository root:

```sh
docker build -t aerotrace:release .
docker run --rm -p 127.0.0.1:8000:8000 aerotrace:release
```

Open http://127.0.0.1:8000. Without data, the app must report that the index is
not ready; it must never invent results. Stop the empty container before running
the data-backed one.

## Run using audited local assets (Bash)

Prepare the corpus and filtered vectors following RELEASE_ACCEPTANCE.md and
SEMANTIC_SEARCH.md. Create a fresh writable state volume for this baseline:

```sh
docker volume create aerotrace-final-state
docker run --rm --name aerotrace \
  -p 127.0.0.1:8000:8000 \
  --mount "type=bind,source=$PWD/data/final,target=/corpus,readonly" \
  --mount "type=bind,source=$PWD/data/embeddings,target=/vectors,readonly" \
  --mount "type=volume,source=aerotrace-final-state,target=/state" \
  aerotrace:release
```

Make sure mounted files are readable by UID 10001. The state volume must be
writable by that UID. Verify health and stats, then exact and semantic search
from the actual browser. Check that POST /api/documents returns 403.

For a public host, the platform must support persistent storage or securely
provision the audited baseline and vectors. Terminate HTTPS at the platform's
reverse proxy, enforce request limits and rate controls, and monitor readiness.
Use one server process. Do not publish the local-write demo. The public
read-only image does not implement authenticated Internet-facing ingestion.
Check host memory limits, storage permissions, restart and actual public URL
before calling deployment complete. The target host has not been selected or
verified by this package.
