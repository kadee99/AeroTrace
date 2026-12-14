# Azure deployment — final release

Public HTTPS URL: https://aerotrace-live.kindsky-0438bfe4.uaenorth.azurecontainerapps.io/

- Azure for Students; resource group aerotrace-rg; app aerotrace-live; environment aerotrace-durable (WorkloadProfiles); region UAE North.
- Consumption profile, external HTTPS ingress to port 8000, insecure connections disabled. Configured 1 CPU / 2 GiB, 0–1 replicas; idle cold starts possible.
- Image: ghcr.io/kadee99/aerotrace:azure-ed0f42f4aca9057c92fb405c03830a728270c392. Build, runtime and authorized ingestion/restart tests passed in https://github.com/kadee99/AeroTrace/actions/runs/49325197880.
- Non-root same-origin frontend/API; public read access; contributor code stored as Azure secret, short-lived signed session, authorization before parsing and rate-limited writes. Persistent Azure Files SMB share mounted at /state/delta. See AUTHORIZED_CLOUD_SUBMISSIONS.md. The project lead retains the key privately.
- Owner's live endpoint checks on 14 December: index ready, 47,723 reports, 64,136 terms, semantic/autocomplete ready, delta generation 0, contribution mode code. Friend reported successful UI checks; exact live submission and Azure Files restart evidence has not been supplied. Docker bind-volume and local persistence tests are separate evidence.
- Previous read-only deployment and its smoke run 49278461481 are historical evidence, not current URL verification. The obsolete apps/environments are slated for cleanup; retain the durable environment and storage share.
- Azure Consumption and Azure Files may consume student credits. Retain spending limit, monitor costs, no Pay-As-You-Go upgrade. Keep the new app available through evaluation.
- Build using the Azure container image workflow on main; deploy a tested immutable tag and verify baseline compatibility with the existing delta before replacing the active writer.
