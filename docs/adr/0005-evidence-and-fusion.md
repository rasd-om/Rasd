# 0005 — Deterministic evidence identifiers and noisy-OR fusion

**Status**: accepted · **Date**: 2026-12-12

## Context

Three agents produce signals about the same customer, often resting on the same underlying fact. A
single suspicious invoice can appear as a document contradiction, an amount mismatch and a price
anomaly. Summing weights would treat one invoice as three independent reasons for suspicion, and
the score would be an artefact of how many rules happened to fire.

## Decision

Two parts.

1. **Evidence identifiers are deterministic**: `uuid5(namespace, "{tenant}:{kind}:{table}:{record}:{version}")`.
   The same fact is always the same row, whoever observed it and however many times analysis runs.
2. **Fusion groups signals that share evidence**, takes the strongest in each group, and combines
   groups by noisy-OR: `1 − Π(1 − wᵢsᵢ)`. Correlated evidence counts once; genuinely independent
   evidence compounds.

Opposing signals (verified context, documented provenance) subtract, and are shown to the analyst
as counter-evidence rather than silently cancelling.

## Consequences

**Good.** The score reflects how many *independent* things are wrong, not how many rules fired.
Re-running analysis produces the same evidence rows, so alert deduplication and the audit trail
stay stable. An analyst can click any signal and see the record it rests on.

**Bad.** Noisy-OR assumes independence between groups, which is an approximation — two different
invoices to the same counterparty are not fully independent. The output is a ranking number on
0–100, **not a probability**, and the interface says so wherever it appears. Grouping by shared
evidence is a heuristic: two signals about genuinely different aspects of the same record are
merged.
