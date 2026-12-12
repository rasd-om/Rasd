# 0004 — Opaque session cookies, not JWTs

**Status**: accepted · **Date**: 2026-12-12

## Context

A compliance platform must be able to end a session immediately: someone is dismissed, a token
leaks, an account is compromised. JWTs are self-contained, which means they stay valid until they
expire.

## Decision

A 32-byte random token in an `httpOnly`, `SameSite=Strict` cookie, stored server-side only as a
SHA-256 hash, with idle and absolute timeouts checked on every request. CSRF uses a double-submit
token compared in constant time. The session is rotated after the MFA step and after a password
change.

## Consequences

**Good.** Revocation is instant and total. Permission changes take effect on the next request, not
at the next token refresh. No token-signing key to rotate. The token value never reaches JavaScript,
so an XSS bug cannot read it.

**Bad.** Every request does a session lookup — a primary-key hit on an indexed hash, which is
cheap, but it is state the API must share. A stateless multi-region deployment would need a shared
session store. `SameSite=Strict` means a link from an external system lands the user on the sign-in
screen.

**Note.** `last_seen_at` is updated at most once a minute to avoid a write on every request.
