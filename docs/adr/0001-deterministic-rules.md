# 0001 — Deterministic rules, not machine learning

**Status**: accepted · **Date**: 2026-12-12

## Context

The platform decides which customers a compliance team should examine. That decision has to be
explainable to an analyst, to a manager approving a closure, to an internal auditor, and
potentially to a regulator reviewing why an institution did or did not act. Supervised learning
would need labelled outcomes the institution does not have; unsupervised anomaly detection produces
scores nobody can defend line by line.

## Decision

All analysis is deterministic. The three agents apply explicit, policy-versioned rules over stored
facts. No model is trained, and no external language model is called — customer data never leaves
the deployment, and the application refuses to start in production with external LLM access
enabled.

## Consequences

**Good.** Every decision reconstructs exactly: the run snapshots its inputs and the policy version,
and the rationale lists the contributing signals with their evidence. A threshold change is a
reviewable diff that can be replayed before activation. No training data, no drift, no retraining
cycle.

**Bad.** The rules are a static target: someone who learns the thresholds can stay under them. The
system finds the typologies it was told about and nothing else. Novel patterns need a human to
notice them and a policy change to encode them. Recall against real-world behaviour is unknown and
is probably much lower than the synthetic benchmark suggests.

**Mitigations.** Thresholds are policy-versioned and changeable without a deploy; the replay tool
shows what a change would do before it is approved; the data model records enough for future
model-assisted ranking to be added as a *ranking* input, not a decision maker.
