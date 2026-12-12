# 0006 — Versioned profiles; ingestion never overwrites a verified fact

**Status**: accepted · **Date**: 2026-12-12

## Context

Customer profiles arrive from core banking, and are also corrected by branch staff who have spoken
to the customer and seen documents. If the nightly feed overwrites what the branch verified, the
verification is worthless and the same data-quality issue reopens every night.

## Decision

`customer_profiles` is append-only and versioned: each row has `version`, `effective_from`,
`effective_to`, a verification status, and per-field provenance recording where each value came
from. When ingestion brings a value that contradicts a **verified** profile, it does not overwrite
it — it raises a `contradictory` data-quality issue for a human to resolve.

## Consequences

**Good.** A past decision can be explained with the profile as it stood at the time. The branch's
verified knowledge survives the next feed. Contradictions between systems become visible work
items instead of silent flapping.

**Bad.** More storage, and every read of "the current profile" is a query for the row with no
`effective_to` rather than a column on the customer. Resolving a contradiction needs a person;
until they act, the issue stays open and the old value stands.
