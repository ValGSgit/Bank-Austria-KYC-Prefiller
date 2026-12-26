# For the security reviewer

The project has not had an independent review. This page is meant to make one quick: what to look at, what has been tried, and where we would attack first.

## Run it

```bash
cd backend && pip install --require-hashes -r requirements.txt -r requirements-dev.txt && python -m scripts.get_ocr_model
pytest
python -m scripts.check_gateway        # the whole pilot setup with throwaway keys; needs OpenSSL 3.5 tools
python -m scripts.check_production     # production mode with sign-in server, virus scanner and containers
python -m scripts.fuzz_uploads 400     # damaged and hostile files against the reader
```

Pilot mode is described in the [README](../README.md#pilot-mode-sign-in-and-encrypted-storage), production mode in [operations.md](operations.md), the rules in [SECURITY.md](../SECURITY.md).

## What is worth protecting

| Asset | Where | Main threat |
| --- | --- | --- |
| Customer documents and values | Encrypted database; memory while reading | Theft of the file; a hostile document taking over the reader |
| Master key | The bank's secret store; removed from the environment at start | Leak through logs, child processes, backups |
| Correct values | Review and approval | A forged document or hidden text that looks fine |
| Audit log | Chained entries in the case, checkpoints outside | Quiet changes by someone with database access, or with the server and the key |

## Where we would look first

1. `backend/app/reader`: opens hostile files with PDFium, Pillow and Tesseract. Can a file get out of the process, reach data, or block the service?
2. `backend/app/auth.py`: sessions, the lock after five tries, the header against requests from other websites.
3. `backend/app/crypto.py` and `store.py`: record header, binding of records to their place, key rotation.
4. `backend/app/routes`: does every route check the session, the case state and the input?
5. `backend/app/sso.py`: the sign-in flow. Can a token, code or state be reused, swapped or forged?
6. `backend/app/scan.py` and `reader/wire.py`, `reader/service.py`: two small protocols of our own making.
7. `deploy/`: gateway, containers.

## What has been tried (23 Dec 2026)

| Tool | Scope | Result |
| --- | --- | --- |
| `scripts.fuzz_uploads` | 129 damaged or hostile files | At first 6 ended the reader without a clear reason; fixed. Now all are read or refused properly |
| Schemathesis 4.36 | 511 generated requests to 11 of 14 routes (not sign-in) | No server error. 15 answers are missing from the generated API description |
| Bandit, now as Ruff rules on every push | All Python code | Nothing to fix. It points at SQL built from text in `store.py`: only fixed table names are inserted there |
| Gitleaks 8.28 | Files and full history | One hit, a dummy key in `tests/test_vault.py` |
| pip-audit, npm audit | All dependencies, on every push | One known exception, explained in SECURITY.md |
| `scripts.check_gateway` | Pilot setup end to end | All checks pass. It led to three fixes in the example gateway |
| `scripts.check_production` (25 Dec 2026) | Production mode with a certified sign-in server, ClamAV, c-icap and both containers | All checks pass. It led to three fixes in the scanner connection |

Semgrep could not load its rules in the test environment and was not used.

These are automatic tools run by the author. They find known patterns, not design mistakes, and **do not replace a review by someone else.**

## Known gaps

- Single sign-on, virus scan and log collection were tested with stand-ins, not with the bank's systems.
- Containers share the host's kernel. The images are not yet pinned to a base image by digest.
- Checkpoints protect only what the log system has already collected; nobody but that system notices if they stop.
- An approver and an auditor see all cases; there is no split by team or branch.
- In a pilot with passwords, someone in the network can lock a colleague out for 15 minutes.
