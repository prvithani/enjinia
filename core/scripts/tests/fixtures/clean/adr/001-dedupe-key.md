# ADR 001: dedupe by the partner event id

Status: accepted (user 0002#1)

## Context

The base dedupes by a hash of the body, pinned by `old-dedupe-by-hash`.
This change deletes that test.
