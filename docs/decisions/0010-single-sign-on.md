# 0010: OpenID Connect for sign-in

Date: 25 Dec 2026 · Status: accepted

## Context

Production needs the bank's own accounts and roles. Which sign-in server the bank uses is not confirmed. The Power Platform it uses runs on Microsoft Entra ID, so that is likely.

## Compared

| Option | For | Against |
| --- | --- | --- |
| OpenID Connect in the application, PyJWT checks the token | Standard, works with Entra ID, Keycloak and others; about 180 lines; MIT licence, no other new package | We maintain the flow |
| The same with Authlib | Complete library | Its web integration needs another session cookie and package; most of it would be unused |
| SAML | Common in banks | XML signatures are a frequent source of security holes; needs a native library |
| Gateway signs people in and passes the name in a header | No code here | Anybody who gets past the gateway can claim any name |

## Decision

OpenID Connect with authorization code and PKCE. PyJWT and `cryptography` check the signature; we do not write that part ourselves. Three roles come from the token.

## Consequences

- Tested against `oidc-provider`, a certified server, in `scripts/check_production.py`, and with forged, swapped and reused tokens in `tests/test_controls.py`. **Not tested with Entra ID.**
- The token's signature is a classical one (RSA or elliptic curves). It is valid for minutes, so recording it today for a later quantum computer gains nothing. The change to post-quantum signatures is the bank's.
- If somebody loses a role, it takes effect at the next sign-in, after eight hours at most.
