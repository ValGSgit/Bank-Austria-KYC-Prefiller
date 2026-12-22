# 0005: Security rests on the bank's key, not on hidden code

Date: 22 Dec 2026 · Status: accepted

## Context

The solution should be specific to the bank, so that someone with the same libraries cannot break it. Altering well-known algorithms or hiding the code would do the opposite: home-made changes are where weaknesses appear, and hidden code leaks.

## Decision

- Standard algorithms, unchanged: AES-256-GCM, HKDF, HMAC-SHA-256, Argon2id.
- What is specific to the bank is the master key, kept in its secret store, and the installation name. All working keys are derived from both.
- Anything uncertain fails closed: pilot mode does not start without its settings, and a record that fails its check does not open.

## Consequences

- The repository can be public, and the bank can have it reviewed by anyone.
- The key needs the care: a backup in the secret store, few people with access. Without it the data is gone.
