# Azure deployment — final release

Public HTTPS URL: https://aerotrace.jollygrass-3285578d.uaenorth.azurecontainerapps.io/

- Azure for Students; resource group aerotrace-rg; app aerotrace; environment aerotrace-env; region UAE North.
- Consumption profile, public HTTP ingress port 8000, insecure connections disabled, no dedicated profile or private network.
- Tested Docker image: ghcr.io/kadee99/aerotrace:azure-5f2bd9ec130c7d3fb4d8cc721d04e2ac3e7ed3bf (public package, immutable commit tag). Build/test under 1 CPU and 2 GiB: https://github.com/kadee99/AeroTrace/actions/runs/49271592873.
- Scale screenshot confirmed 0–1 replicas, cooldown 300 seconds, polling 30 seconds, HTTP scaler. Idle startup delay possible. Verify active revision resource allocation in portal; intended 1 CPU / 2 GiB.
- Public runtime uses app.public_web:app, non-root, serves built UI and FastAPI on one origin. Public POST and jobs denied, even if local write env is set. Real baseline files and filtered vectors built into image. No public persistent writes, secrets or Azure Registry needed.
- Live test https://github.com/kadee99/AeroTrace/actions/runs/49278461481: corpus 47,723, terms 64,136, exact runway 19,715, semantic engine 9,107, five suggestions, detail identity, write denial.
- Check /api/health and /api/stats; verify readiness before evaluating results. Local writable variant via LOCAL_VIVA_RUNBOOK.md.
- Azure Consumption free allowances and student credits are not unlimited. Keep spending limit enabled; monitor Education overview and Cost Management. Do not upgrade to Pay-As-You-Go. Keep app available for grading; no resources should be deleted until the team confirms evaluation is complete.
- Rebuild workflow azure-image.yml on feat/kareem/azure-image; use a newly tested immutable tag, not an unverified latest tag, to create a new revision. Public smoke workflow checks the deployed URL. Regional student restrictions were resolved by choosing UAE North, an authorized region.
