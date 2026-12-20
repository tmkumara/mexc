# MEXC Market Intelligence Scanner - Development Rules

## Project

- Goal: GOAL-001
- Product: 4H Crypto Market Intelligence Scanner
- Development branch: feature/market-scanner-v1
- Runtime: Python 3.12
- Architecture: Modular monolith
- Database: SQLite

## Mandatory Rules

RULE-001: Improve algorithms using measurable evidence, versioned
baselines, regression tests and independent out-of-sample validation.

RULE-002: Implement a fresh system. Do not reuse legacy strategy code.

RULE-003: Use free market data. No paid market data or AI APIs.

RULE-004: Prevent look-ahead bias and repainting.

RULE-005: Use confirmed 4H candles for actionable analysis.

RULE-006: BTC is the mandatory market benchmark.

RULE-007: Discover and analyze the dynamic crypto market universe.

RULE-008: Persist candidate lifecycle and history in SQLite.

RULE-009: Preserve original projections, signals and outcomes.

RULE-010: Automatic trading and order execution are out of scope.

RULE-011: Maintain a lightweight application architecture.

RULE-012: Secure authentication, sessions and secrets. Never commit
credentials, tokens or runtime databases.

RULE-013: Automated testing is mandatory for every module.

RULE-014: Implement changes through small, identifiable tasks.

RULE-015: Update project documentation after each completed task.

RULE-016: Never replace main without explicit user approval.

RULE-017: Never deploy to production without explicit user approval.

RULE-018: Never enable public alerts before validation and approval.

RULE-019: Never automatically promote experimental algorithms.

RULE-020: Never fabricate missing market data or validation results.

## Development Workflow

1. Select the next pending task.
2. Verify dependencies and current repository state.
3. Review applicable requirements and architecture.
4. Implement the smallest testable change.
5. Run automated tests and inspect actual results.
6. Resolve failures before task completion.
7. Record verification evidence.
8. Update documentation and project status.
9. Create a task-specific Git commit.
10. Continue to the next approved task.

## Documentation

Read docs/PROJECT_STATUS.md before starting work.
Read docs/TASKS.md to identify the next task.
Read docs/REQUIREMENTS.md and docs/ARCHITECTURE.md before implementation.
Read docs/DECISIONS.md before changing approved behavior.

Research thresholds are not validated trading rules.
Do not report a task as complete without verification evidence.

## Git Safety

Preserve legacy-main-20261218 and legacy-local-main-20261218.
Do not modify the legacy repository or existing production deployment.
Do not commit .venv, secrets, runtime data or logs.
Main replacement requires a separately approved force-with-lease operation.
Production deployment requires separate approval.
