# Architecture decision records

Each record states the decision, why it was taken, and what it costs. They are written as of
2026-12-12 and describe this build.

| # | Decision |
| --- | --- |
| [0001](0001-deterministic-rules.md) | Deterministic rules, not machine learning |
| [0002](0002-row-level-security.md) | PostgreSQL row-level security for tenant isolation |
| [0003](0003-postgres-job-queue.md) | PostgreSQL as the job queue, not a broker |
| [0004](0004-opaque-sessions.md) | Opaque session cookies, not JWTs |
| [0005](0005-evidence-and-fusion.md) | Deterministic evidence ids and noisy-OR fusion |
| [0006](0006-versioned-profiles.md) | Versioned profiles; ingestion never overwrites a verified fact |
| [0007](0007-branch-verification.md) | Branch verification as a first-class workflow |
| [0008](0008-no-component-library.md) | A hand-written CSS design system |
