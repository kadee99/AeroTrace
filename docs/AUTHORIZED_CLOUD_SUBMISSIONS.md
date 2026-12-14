# Authorized online contributions

The public site remains searchable without authentication. The contributor modal appears only when the public backend advertises `code` access. A private random 32–128 character URL-safe code is stored as an Azure Container Apps secret, never in Git or built JavaScript. The backend exchanges it for a signed 30-minute bearer token held only in the open page's React state. Restart or code rotation invalidates all tokens. Anonymous manual, JSON, TXT and job requests are denied before parsing. The single serving process limits failed unlock responses and accepted write requests; this is shared-code authorization, not individual accounts, audit identity or comprehensive denial-of-service protection. The project lead retains the private code and can authorize a demonstration in person; do not publish or include the key in the submission. Rotate if disclosed. All users with the code can submit and poll jobs. No unrestricted public writes.

## Storage and configuration

Azure Container Apps Consumption has ephemeral container storage. Use a dedicated classic Azure Files SMB share in the same allowed region and attach it as a read/write volume at exactly `/state/delta`. Keep the existing immutable image's corpus and vector files intact; only delta files are stored on the share. The app advertises read-only unless both the secret and exact HTTPS origin are set and the delta directory is a writable mount. The public process takes an exclusive file lock to refuse simultaneous writers. Use one Uvicorn worker, single active revision and max replicas 1. Do not use parallel deployments sharing a writable delta; for future changes, stop the old writer before starting another. Do not reuse the share with a different baseline generation. The code does not guarantee that every remote filesystem supports the rename and lock semantics; verify them on the actual mounted Azure share before relying on durability.

Environment variables:
- `AEROTRACE_SUBMISSION_CODE`: secret reference to the randomly generated private code.
- `AEROTRACE_SUBMISSION_ORIGIN`: `https://aerotrace-live.kindsky-0438bfe4.uaenorth.azurecontainerapps.io` (no trailing slash).
- `AEROTRACE_DELTA_DIR`: `/state/delta` (image default).
- Do not enable `AEROTRACE_LOCAL_WRITES` on the public container.

See [Microsoft's storage mount tutorial](https://learn.microsoft.com/en-us/azure/container-apps/storage-mounts-azure-files). Azure Files storage and transactions can consume student credits; keep the student spending limit, cap replicas and monitor costs. Do not provision a paid upgrade. Azure deployment requires the subscription owner's management access.

## Verification

Run quality CI including local, public-read-only and contributor UI tests, and the Azure image workflow. The latter runs real full-corpus authorized manual/TXT/JSON additions on a disposable mounted Docker volume and checks new-term search results after restart before publication. The bind-volume test is not evidence of Azure Files behavior. After activating the new immutable image with the actual Azure Files share and secret, verify /api/stats and /api/submission/access, anonymous denial, wrong code denial, successful unlock, authenticated input validation, and (with clearly identified non-sensitive demonstration data) real indexing and restart persistence. Retain actual measurements separately. No real credentials or contributed content should enter GitHub or logs.

Live deployment on 14 December: aerotrace-live in aerotrace-durable (WorkloadProfiles), UAE North; the owner's endpoint checks confirmed index readiness, 47,723 baseline documents and mode code. Express environments rejected storage mounts and are not the final deployment. The actual Azure Files restart/ingestion evidence remains to be collected; do not confuse the Docker bind-volume test with cloud verification.
