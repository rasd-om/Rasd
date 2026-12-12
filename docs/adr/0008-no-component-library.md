# 0008 — A hand-written CSS design system

**Status**: accepted · **Date**: 2026-12-12

## Context

The brief specifies an exact visual language: a dark tactile interface with named colour tokens, an
8-pixel grid, 12–18 px radii, a 0.98 press scale over 100–160 ms, reduced-motion support, WCAG AA
contrast, and risk never encoded by colour alone. It must also mirror completely for Arabic.

## Decision

About 400 lines of CSS driven by custom properties, with no component framework and no CSS-in-JS.
Layout uses logical properties (`margin-inline-start`, `inset-inline-end`, `border-inline-start`)
throughout, so one stylesheet serves both directions.

## Consequences

**Good.** The tokens in the stylesheet are the tokens in the specification — no translation layer,
no fighting a framework's defaults to reach a specific shade or radius. Right-to-left needs no
second stylesheet and no mirroring build step. The whole interface ships in 31 KB of CSS
(12 KB gzipped).

**Bad.** Components that a library would have given us — dialog focus trapping, roving-tabindex
tabs, accessible table sorting — are hand-written and hand-tested, which is where accessibility
bugs hide. There is no committed automated accessibility audit, so that risk is real and is listed
in known-issues.md. New contributors have no component documentation to read beyond the stylesheet
itself.
