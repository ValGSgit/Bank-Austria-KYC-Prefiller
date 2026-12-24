# 0006: Ready for new keys and new methods

Date: 22 Dec 2026 · Status: accepted

## Context

KYC records are kept for years. Over that time keys must be changed, methods age, and quantum computers may break today's public-key cryptography. Stored records said neither how nor with which key they were sealed, so changing either later would have been a risky one-off migration.

## Decision

- Every sealed record starts with an authenticated header: format, method number, key id.
- One script seals everything again under a new key, all or nothing, with the application stopped.
- The application itself uses no public-key cryptography. Post-quantum protection is needed for the connection only, and belongs in the gateway: hybrid X25519MLKEM768, so it is safe as long as either half holds.
- A small check tells whether a server really offers that exchange.

Considered and left out: wrapping data keys with ML-KEM. With one key holder it adds a method and a key without protecting anything that AES-256 does not already protect.

## Consequences

- Changing the key takes the application offline. For a pilot that is minutes; a large installation would need to do it record by record.
- The gateway needs OpenSSL 3.5 or newer.
