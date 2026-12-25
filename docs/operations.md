# Running it in production

Production mode is prepared and tested with made-up data. It is **not cleared for real customer data**: that needs the bank's own security review and a penetration test ([what is missing](../SECURITY.md#not-done-yet-required-before-real-data)).

## Parts

| Part | Runs as | Network | Holds |
| --- | --- | --- | --- |
| Gateway | The bank's, or NGINX with `deploy/nginx.conf` | Staff's browsers | Certificate |
| Application | Container `kyc-app` | Gateway, sign-in server, virus scanner | Master key, database, checkpoint file |
| Reader | Container `kyc-reader` | **None** | Nothing; opens the documents |

```bash
cd backend && python -m scripts.get_ocr_model && cd ..
docker compose -f deploy/compose.yaml build
docker compose -f deploy/compose.yaml up -d
```

`python -m scripts.check_production` runs all of it with a real sign-in server, a real virus scanner and throwaway keys, and goes through a case. CI does the same on every push.

## Settings (`deploy/kyc.env`, provided by the bank's secret store, never committed)

Production mode refuses to start if one of these is missing.

| Variable | Meaning |
| --- | --- |
| `KYC_MASTER_KEY`, `KYC_DEPLOYMENT` | Key and name of the installation, as in pilot mode |
| `KYC_SSO_ISSUER`, `KYC_SSO_CLIENT_ID`, `KYC_SSO_CLIENT_SECRET` | The bank's OpenID Connect server, for example `https://login.microsoftonline.com/<tenant>/v2.0` |
| `KYC_PUBLIC_URL` | Address staff use, for example `https://kyc.bank.example`. Register `<address>/api/session/sso/callback` at the sign-in server |
| `KYC_SCANNER` | `icaps://scanner.bank.example/avscan`, or `clamd:/path/to/socket` for ClamAV on the same machine |
| `KYC_KEEP_EXPORTED_DAYS` | Days until a case is deleted after its last export |
| `KYC_KEEP_OPEN_DAYS` | Days until a case that was never exported is deleted after its last change |

`compose.yaml` sets the reader's socket, the database and the checkpoint file. Optional:

| Variable | Default | Meaning |
| --- | --- | --- |
| `KYC_ROLE_REVIEWER`, `KYC_ROLE_APPROVER`, `KYC_ROLE_AUDITOR` | `kyc-reviewer`, … | The bank's names for the roles |
| `KYC_SSO_ROLE_CLAIM` | `roles` | Where the token lists them |
| `KYC_FOUR_EYES` | off | `1`: whoever worked on a case cannot approve it |

## Roles

| | Read cases and audit log | Upload, correct, confirm | Approve | Export |
| --- | --- | --- | --- | --- |
| Reviewer | Yes | Yes | No | Yes |
| Approver | Yes | No | Yes | Yes |
| Auditor | Yes | No | No | No |

One person can have several. Roles are read at sign-in, so a change at the bank takes effect at the next one, after eight hours at most.

## Virus scanner

At the start the application sends the harmless EICAR test file, alone and inside an archive as large as the largest accepted document, and two harmless files. It does not start unless the answers are right. This matters: the open-source ICAP server we tested lets files over 5 MB through **unscanned** with its usual settings and reports them as clean.

If the scanner stops answering later, uploads are refused.

## Checkpoints

Every change adds a line to `/anchors/checkpoints.log`: a running number, the time, the case number and keyed hashes, no customer data. **The file alone protects nothing.** The bank's log collector has to forward each line at once to a system that the application's administrators cannot change.

Two alarms belong there:

- no line for more than seven hours (one comes at least every six),
- a gap in the numbers.

To check, export the lines from the log system and run, on a copy of the database and by somebody who does not administer the server:

```bash
python -m scripts.check_audit exported-lines.txt
```

## Backup and restore

```bash
python -m scripts.backup /backups              # while the application runs; tests the copy at once
python -m scripts.backup --test /backups/kyc-20270201-020000.db
```

A copy is useless without the master key, so keep the key elsewhere and test that it is really there. Copies still contain deleted cases: keep them no longer than the deletion rules allow.

**Restoring, and the drill for it (at least twice a year):**

1. Stop the application. Keep the damaged database for the investigation.
2. Test the copy with `--test`. Put it in place of the database.
3. Run `check_audit` with the lines from the log system. It names the last checkpoint the copy knows and how far the log goes on: everything in between is lost and has to be entered again.
4. Set `KYC_FIRST_NUMBER` above the highest case number in the log, so that no number is used twice.
5. Start. Cases whose period is over are deleted again within a minute.
6. Write down how long it took and what was lost. Those two numbers are the result of the drill.

Checkpoint numbers continue from the copy and repeat some that the log already has. After a restore, begin a new export for `check_audit` from that day.

## How long to keep cases

The law's long periods are about the bank's official records: in Austria currently ten years after the business relationship ends ([FM-GwG section 21](https://ris.bka.gv.at/Dokumente/Bundesnormen/NOR40230839/NOR40230839.pdf)); from 10 July 2027 the EU rule of five years applies ([Regulation 2024/1624, article 77](https://www.springlex.eu/en/packages/aml/amlr-regulation/article-77/)). This tool holds a working copy. Once a case is exported and stored in the bank's system, it can go here after days or weeks. The bank's compliance and data protection officers set both periods; this page is not legal advice.
