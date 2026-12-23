# For the security reviewer

The project has not had an independent review. This page is meant to make one quick: what to look at, what has been tried, and where we would attack first.

## Run it

```bash
cd backend && pip install --require-hashes -r requirements.txt -r requirements-dev.txt && python -m scripts.get_ocr_model
pytest
python -m scripts.check_gateway        # the whole pilot setup with throwaway keys; needs OpenSSL 3.5 tools
python -m scripts.fuzz_uploads 400     # damaged and hostile files against the reader
```

Pilot mode is described in the [README](../README.md#pilot-mode-sign-in-and-encrypted-storage), the rules in [SECURITY.md](../SECURITY.md).

## What is worth protecting

| Asset | Where | Main threat |
| --- | --- | --- |
| Customer documents and values | Encrypted database; memory while reading | Theft of the file; a hostile document taking over the reader |
| Master key | The bank's secret store; removed from the environment at start | Leak through logs, child processes, backups |
| Correct values | Review and approval | A forged document or hidden text that looks fine |
| Audit log | Chained entries in the case | Quiet changes by someone with database access |

## Where we would look first

1. `backend/app/reader`: opens hostile files with PDFium, Pillow and Tesseract. Can a file get out of the process, reach data, or block the service?
2. `backend/app/auth.py`: sessions, the lock after five tries, the header against requests from other websites.
3. `backend/app/crypto.py` and `store.py`: record header, binding of records to their place, key rotation.
4. `backend/app/routes`: does every route check the session, the case state and the input?
5. `deploy/nginx.conf`.

## What has been tried (23 Dec 2026)

| Tool | Scope | Result |
| --- | --- | --- |
| `scripts.fuzz_uploads` | 129 damaged or hostile files | At first 6 ended the reader without a clear reason; fixed. Now all are read or refused properly |
| Schemathesis 4.36 | 511 generated requests to 11 of 14 routes (not sign-in) | No server error. 15 answers are missing from the generated API description |
| Bandit, now as Ruff rules on every push | All Python code | Nothing to fix. It points at SQL built from text in `store.py`: only fixed table names are inserted there |
| Gitleaks 8.28 | Files and full history | One hit, a dummy key in `tests/test_vault.py` |
| pip-audit, npm audit | All dependencies, on every push | One known exception, explained in SECURITY.md |
| `scripts.check_gateway` | Pilot setup end to end | All checks pass. It led to three fixes in the example gateway |

Semgrep could not load its rules in the test environment and was not used.

These are automatic tools run by the author. They find known patterns, not design mistakes, and **do not replace a review by someone else.**

## Known gaps

- One role for everybody; whoever signs in sees all cases.
- No malware scanner, no retention rules, no backups.
- An old copy of the whole database can be put back unnoticed.
- Someone in the network can lock a colleague out for 15 minutes with wrong passwords.
- The reader shares the application's user account. It has no network access on Linux systems that allow it; otherwise the application logs a warning and a container has to provide that.
