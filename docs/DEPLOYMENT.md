# Deployment

Windows local development/research, VPS shadow then approved production. Python venv, systemd, localhost FastAPI behind HTTPS Nginx. Verify shared VPS resources and existing services before changes. No heavy backtests on VPS.

/opt/mexc-scanner/current symlink to releases/v1.0.0; shared/config, shared/data, shared/backups, shared/.env; logs separate. Versioned releases, consistent SQLite backups, migration compatibility and tested rollback. Scripts setup.ps1, run.ps1, test.ps1, build-release.ps1, deploy.sh, rollback.sh, backup.sh, health-check.sh planned.

Fresh branch unrelated history: preserve both legacy tags; local acceptance then explicit main replacement approval using force-with-lease; verify remote baseline before operation. Separate deployment approval; shadow and historical acceptance before public alerts. Existing legacy production untouched until approved migration.

<!-- planning-supplement-v1 -->
## Release verification
Before main replacement verify remote expected commit and preserved tags; use explicit force-with-lease only after approval. Version v1.0.0 planned. Before VPS migration verify resource capacity, existing service health, HTTPS, secrets permissions, consistent SQLite backup and restore. Rollback must account for schema compatibility; never assume binary rollback reverses migrations. Shadow acceptance and public alert approval separate from deployment approval.
