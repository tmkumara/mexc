# TASK-0004 SQLite storage acceptance

Persistent reconciliation uses `storage.operations.reconcile_persistent` with a running `Writer` and a registered contract. Exchange clock and confirmed 4h series are validated before the write transaction. Candles and checkpoint commit together. Reopening the writer and replaying the same series must insert zero candles. Conflicting confirmed candles must leave the prior checkpoint and stored series unchanged.

Backups use SQLite online backup and integrity/foreign-key checks. Restore targets must not exist. Archive evidence before pruning priority snapshots; hourly and 4h snapshots are retained. Never activate a restored database while a writer is running.

The finalization test uses temporary databases and a mocked exchange. It measures initial reconciliation and restart replay on the local machine; no performance SLA was supplied. See `output/task-0004-storage-finalization.txt` for measured timings and regression results.

Scope limitation: this verifies the existing persistent reconciliation API, not scanner scheduler/CLI wiring or abrupt process termination. Those require review of the runtime entry points and a separate acceptance gate. No live exchange or production database is used.