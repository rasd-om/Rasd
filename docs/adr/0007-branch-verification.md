# 0007 — Branch verification as a first-class workflow

**Status**: accepted · **Date**: 2026-12-12

## Context

Most alerts in AML work are not evidence of crime — they are evidence of missing or stale
information. The customer sold a property, changed jobs, or started exporting. The institution's
own branch staff can confirm that in a phone call. Treating every such case as an investigation
wastes the compliance team and annoys the customer.

## Decision

A verification request is a tracked object with its own reference, recipient, due date, SLA
escalation and audit trail. Raising one moves the case to `awaiting_verification`, which pauses the
investigation clock and accrues external-wait time separately. The branch response is reviewed by
someone other than the responder; accepting it creates a new verified profile version, resolves the
data-quality issues it covers, and queues re-analysis automatically.

**The branch officer sees only what they need**: the customer's name, identifier and branch, the
fields being asked about, and the instructions. No score, no alert, no case, no report. This is
enforced by a dedicated serialiser and asserted in tests by comparing the exact key set of the
payload.

## Consequences

**Good.** Information gaps get closed by the people best placed to close them. Time spent waiting
on a branch is not counted as compliance effort. Re-analysis after verification is automatic, so an
explained deviation stops being an alert without anyone having to remember to re-run anything.

**Bad.** It depends on branch staff actually responding; overdue requests escalate to managers but
the system cannot make anyone answer. It adds a second human step to many cases. And it only works
if the branch's view really is minimal — which is why that is tested explicitly rather than trusted.
