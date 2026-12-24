# 0009: NGINX as the example gateway

Date: 23 Dec 2026 · Status: accepted

## Context

The connection must use the hybrid post-quantum key exchange X25519MLKEM768 and nothing weaker. Until now the example configuration had never run with it.

## Compared

The whole application was run behind each gateway with `python -m scripts.check_gateway`: sign-in, upload of three scans, review, approval and Word download, over a connection that offers only the hybrid exchange.

| | NGINX 1.31.11, OpenSSL 3.5.10 | Caddy 2.11.9 |
| --- | --- | --- |
| Hybrid exchange works; classical clients and TLS 1.2 are refused | Yes | Yes |
| Complete case, upload limit, protective headers | Yes | Yes |
| Slows down password guessing across many names | Yes, built in | No, needs an extra module |
| Memory when idle | about 19 MB | about 55 MB |
| Licence, cost | BSD-2, free | Apache-2.0, free |

Serving directly from Python was left out: Python 3.13 cannot restrict the key exchange, so weaker connections could not be refused.

Chrome 158 worked through a case over this connection and reported X25519MLKEM768 for every request.

## Decision

NGINX. Caddy is a sound second choice where its automatic certificates matter. If the bank's own gateway takes this role, `scripts/check_tls.py` tests it.

## Consequences

- The test found gaps in the example, now closed: the page could be framed by other sites, and documents were buffered in files at the gateway.
- NGINX must be built with OpenSSL 3.5 or newer. Many Linux distributions still ship an older one.
- Certificates still use classical signatures.
