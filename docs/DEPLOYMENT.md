# Deployment and release

## Local development
Use the README quick start; default runs only on loopback. To use a fresh data directory set DATA_DIR in the process environment. Local mode uses SQLite. Run the API and worker separately when exploring process boundaries:

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# In a second terminal with the same directory and environment:
python -m app.worker
```

Install Python dependencies and the Tesseract English binary first. To enable optional LLM extraction, set LLM_ENABLED=true, LLM_API_KEY as a secret, LLM_MODEL and LLM_API_URL if needed; never commit keys. This sends extracted invoice text to the configured service; use fictional data only. The provider path needs independent integration testing.

## Container configuration
Docker Compose runs PostgreSQL 16 plus a separate API and worker. Set .env as described in README, use URL-safe random POSTGRES_PASSWORD and API_TOKEN values; bind stays localhost. Verify `docker compose ps`, `docker compose logs worker`, API /health and the review workflow. /health is liveness only, not a DB readiness check. This original environment did not have Docker/PG available, so test this path before claiming support in production. Back up database volumes before migration and never delete volumes with important data.

## GitHub release
Create a new empty repository named intelligent-invoice-processing under your own GitHub account. On a local machine with Git and GitHub authentication, unzip the project, enter its root, and run:

```bash
git init -b main
git add .
git status
git commit -m "Build invoice intelligence and human review pipeline"
git remote add origin https://github.com/Aswathi846/intelligent-invoice-processing.git
git push -u origin main
```

Check git status before committing; .env, virtual environment, var database, caches, and local logs must be excluded. If the repository already has a history, clone it first, copy the project into that clone and commit; don't force-push. Inspect Actions for the live CI result.

## Proposed cloud architecture (not deployed)
For a real evaluation: private object storage for documents, managed SQL database, container services for API and worker, secure identity provider and least-privilege service roles, secret manager, central log/metrics with document contents excluded. Place services in private networks and use authenticated TLS ingress. Add content budgets, sandboxed parsers, lifecycle policies, encryption, backups/restore tests, alerting and health checks. Add production load and security tests before exposing it. This is a design proposal, not an AWS deployment.
