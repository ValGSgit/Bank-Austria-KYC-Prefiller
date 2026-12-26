# Security

This prototype is built to handle KYC documents, so it treats every upload and every typed value as untrusted. This page lists what is checked, where, and what is still missing before any real customer data could be used.

## Reporting a problem

Open a GitHub issue **without** sensitive details and ask for a contact, or email the maintainer through the address on the GitHub profile. Never attach real customer documents.

## What protects the data

Every library used here is public, and anyone can read this code. Neither is a weakness, as long as nothing depends on them being secret. The protection is the **master key**, which belongs to the bank and is never in this repository.

- **Encryption at rest.** Cases, page images, users and stored model answers are encrypted record by record with AES-256-GCM. The database file shows case numbers and record counts, nothing else.
- **Bound to one installation.** Working keys are derived (HKDF) from the master key and `KYC_DEPLOYMENT`. The same software elsewhere, or a copy with another key, cannot open or fake the data.
- **Bound to one place.** Each record's table and id are authenticated, so records cannot be swapped or altered unnoticed.
- **Audit chain.** Every audit entry carries an HMAC over itself and the entry before it. Changing, removing or reordering entries stops the case from opening.
- **Checkpoints outside.** Somebody with the server and the key could write a new, valid history. In production every change therefore also leaves a line that the bank's log system keeps, and `python -m scripts.check_audit` compares: rewritten history, changed values, cases that disappeared and old copies of the database are found ([decision 0012](docs/decisions/0012-records-that-can-be-checked.md)).
- **Limits of this.** Whoever holds the running server and its key can read the data. Checkpoints protect only what the log system has already collected.

Demo mode keeps everything in memory under a random key and is for sample documents only. API responses carry `Cache-Control: no-store`. `.gitignore` blocks databases, keys, `uploads/` and `real-data/`.

### Changing the key

`python -m scripts.rotate_key` seals every record again under a new master key, in one step: either all records change or none. It opens and checks everything first, and refuses to run while the application is using the database. Do it on a schedule the bank sets, and at once if the key may have leaked. Old backups still open with the old key, so keep that key exactly as long as they exist.

Each record names its method and key (`KYC`, method number, key id), and this header is authenticated. A new method can therefore be added next to the old one and brought in with the same script.

## Quantum computers

- **Stored data** uses only symmetric methods with 256-bit keys (AES-256, HMAC-SHA-256). They are considered safe against quantum computers. The post-quantum standards FIPS 203, 204 and 205 replace public-key methods. The application uses one only to check the short-lived tokens of the bank's sign-in server.
- **Connections** depend on the gateway. Recorded HTTPS traffic could be decrypted years later if it used only classical key exchange. `deploy/nginx.conf` allows only the hybrid X25519MLKEM768 (RFC 10024), and `python -m scripts.check_tls <host>` tests any server for it.
- **Outside this project:** certificates and the bank's single sign-on still use classical signatures. They are not at risk from recording today's traffic and are the bank's to migrate.

No certification is claimed. On 23 Dec 2026 a complete case went through NGINX 1.31.11 with OpenSSL 3.5.10 over this exchange, with command-line tools and with Chrome 158. Clients without it and TLS 1.2 were refused. Repeat it with `python -m scripts.check_gateway`.

## Opening documents

PDF and image parsers are where a hostile file could do harm. They run in a separate process (`app/reader`) that gets no key, no database path and no other settings, with limits on memory, CPU time, file size and total time. What it returns is checked like user input and limited in size. Before opening a file it gives up network access for good (Linux; where the system does not allow that, the application logs a warning).

In production the reader runs alone in a container (`deploy/reader.Dockerfile`, `deploy/compose.yaml`): no network at all, no key, no database, read-only files, an account without privileges, and limits on memory, processor and number of processes. The application reaches it through a Unix socket and trusts its answers as little as before. In a pilot without containers it is a process under the same account.

Before anything opens a document, the bank's **virus scanner** checks it (ICAP over TLS, or ClamAV on the same machine). Without a clear answer the upload is refused, and the application does not start with a scanner that misses the test file ([decision 0011](docs/decisions/0011-scan-then-isolate.md)).

- **Hidden text.** A PDF can store other text than it shows. Every page is also read from its picture; a value the picture does not show is flagged.
- **Damaged files.** `python -m scripts.fuzz_uploads` feeds damaged and hostile files to the reader; each must be read or refused with a clear reason.
- **Images.** Only PNG and JPEG decoders are enabled; very large images are refused before they are unpacked.

## Sign-in (pilot mode)

- Argon2id password hashes, at least 12 characters, stored encrypted.
- Random session tokens in `HttpOnly`, `Secure`, `SameSite=Strict` cookies; ended by sign-out, 30 minutes idle, 8 hours, or a restart.
- Five wrong attempts lock a name for 15 minutes. Unknown names behave the same. The downside: someone inside the network can lock out a colleague.
- Requests that change something need a header other websites cannot send.
- Every route needs a session; a test walks all routes to make sure.

This is for a pilot with a few people.

## Sign-in (production)

- The bank's single sign-on over OpenID Connect, with authorization code and PKCE. The password sign-in is off ([decision 0010](docs/decisions/0010-single-sign-on.md)).
- Tokens must be signed by the bank's server with a public-key method from a fixed list, and be meant for this application and this attempt. Each attempt works once, for ten minutes, in the browser that began it.
- Three roles from the token: reviewer, approver, auditor. The API checks them on every request; the screen only hides what is not allowed. Without a role there is no access.
- Optional four-eyes rule: whoever worked on a case cannot approve it.
- Sessions work as in the pilot. A role taken away at the bank takes effect after eight hours at most.

## Deletion

- Cases are deleted a set number of days after their last export, or after their last change if never exported. Page images and stored model answers go too.
- What remains is an encrypted note with case number, time and reason. Numbers are never used again.
- Production refuses to start without both periods. Backups need a limit of their own.

## Language model (off by default)

- Only a server on the same machine, or an HTTPS host the bank listed, is accepted. No proxies, no redirects.
- The model can only point at words that stand on a line of the document, letter for letter. Instructions hidden in a document can therefore at worst make it point at the wrong line, and a person checks every one of its suggestions.
- Its first answer for a document is stored (encrypted) and reused, so results do not change between runs.

## Dependencies

`requirements.txt` and `package-lock.json` pin every package with its hash; CI refuses anything else and checks for known vulnerabilities on each push.

Known exception: CVE-2026-137940 (Pillow, no fix released on 22 Dec 2026) crashes a program that divides pixels with ImageMath on a crafted TIFF. This app uses no ImageMath, accepts no TIFF, and opens images in the separate process.

## Uploads

Implemented in `backend/app/uploads.py`, mirrored for instant feedback in `frontend/src/validation.js`. The API check is the one that counts.

| Check | Rule | Answer |
| --- | --- | --- |
| Count | At most `KYC_MAX_FILES` (10) per case, at least one | 422 |
| Request size | Counted while the request arrives, before the framework stores it (`app/limits.py`): 30 MiB for an upload, 64 KiB for anything else | 413 |
| File size | At most `KYC_MAX_FILE_BYTES` (10 MiB) per document, checked once the request is in | 413 |
| Empty | Files with no content are refused | 422 |
| Type | Decided by the file's signature (first bytes), never by the browser's content type | 415 |
| Extension | Must agree with the signature (a PDF must end in `.pdf`) | 415 |
| Accepted | PDF, JPEG, PNG; UTF-8 plain text (samples) | 415 |
| Readable | Must open. Refused with a reason: encrypted, more than `KYC_MAX_PDF_PAGES` (30) pages, image with a long side under 900 pixels or more than 60 million pixels in total, no readable text | 422 |
| File name | Base name only (no folders), Unicode NFC, control and direction-override characters removed, unsafe characters replaced, at most 80 characters, duplicates renamed | — |
| Text volume | At most `KYC_MAX_TEXT_CHARS` read per document, 500 characters per line, control characters removed | — |
| Customer type | Must be one of the configured types | 422 |

## Typed values

Implemented in `backend/app/inputs.py`; formats are set per field in `backend/app/config/*.json`.

- Every value is normalised before it is stored or logged: Unicode NFC; control characters and invisible formatting characters (zero-width, bidirectional overrides) removed; whitespace collapsed.
- Length: per-field `max_length`, a global cap of `KYC_MAX_FIELD_CHARS`, and a 1000-character limit on the raw value.
- Formats: `date` (DD.MM.YYYY and a real date), `id_document` (6 to 12 capital letters or digits), `yes_no`, `name` (letters, spaces, apostrophes, hyphens, dots), `text`.
- Values read from documents go through the same checks. One in the wrong format is flagged and must be corrected; it cannot be confirmed as is.
- A date of birth must be in the past. An expired ID date is flagged, whether it was read or typed.
- A rejected value never replaces the stored one; the answer is 422 with a message the screen shows next to the field.
- Path parameters are pattern-checked (`KYC-` plus four digits; field ids in lower case), so ids cannot carry paths or other syntax.

## Output

- The frontend renders values as text only. There is no `v-html` or `innerHTML` anywhere; reviews must keep it that way.
- The CSV export prefixes values that start with `=`, `+`, `-`, `@`, tab or carriage return with `'`, so Excel or LibreOffice cannot run them as formulas.
- The Word export fills placeholders in one pass, so a typed `{{placeholder}}` stays plain text.
- Fonts are bundled. The page makes no request to any other server, so no visitor data reaches a font provider.
- API responses carry `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, a restrictive `Permissions-Policy` and `Content-Security-Policy: default-src 'none'`.
- The frontend page sets its own Content-Security-Policy (scripts from the same origin only, no plugins, no foreign form targets).
- CORS allows only the configured origins and only `GET`, `POST`, `PATCH` and `DELETE`.

## Not done yet (required before real data)

- **An independent penetration test and the bank's own security review.** [docs/security-review.md](docs/security-review.md) is prepared for it. Everything on this page was tested by its author only.
- Connecting the bank's real sign-in server, virus scanner and log system. All three were tested with stand-ins that speak the same standards.
- The bank's decisions: roles, four-eyes rule, deletion periods, how long backups are kept.
- The restore drill in the bank's environment ([docs/operations.md](docs/operations.md#backup-and-restore)).
- HTTPS and rate limits as in `deploy/nginx.conf`, confirmed on the bank's own server with `scripts.check_tls`.
- Deleting a single case on request, for example when the wrong documents were uploaded.
