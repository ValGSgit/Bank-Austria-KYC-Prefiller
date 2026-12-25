# 0012: Checkpoints outside, deletion on time

Date: 25 Dec 2026 · Status: accepted

## Context

The audit chain shows changes by anybody without the master key. Somebody who controls the server **and** the key could still write a new history that looks valid, or put back an old copy of the database. Cases were also kept for ever.

## Compared: where checkpoints go

| Option | For | Against |
| --- | --- | --- |
| Lines in a file that the bank's log system collects | Every bank has one, no cost, no new connection | Protects only what was already collected; the collector must be fast |
| Time stamps from a certified service (RFC 3161) | Legally strong | Costs per stamp, needs internet, classical signatures |
| Storage that cannot be overwritten (WORM) | Strong | Product decision of the bank; the file can go there as well |
| A public blockchain | Cannot be changed | Publishes when the bank handles cases; no benefit over the above |

## Decision

- Every change writes one line in the same step as the change itself. If a line cannot be written, further changes are refused.
- A line holds keyed hashes of the audit log and of the whole case, so a changed value is found even without an audit entry. It holds no customer data.
- `scripts/check_audit.py` compares later and names the case.
- Cases are deleted a set time after export, or after the last change if never exported. A note without customer data remains, and case numbers are never used again.

## Consequences

- Whoever controls the server can stop the lines, but not take back those already collected. The log system has to raise an alarm when they stop.
- Somebody with server and key can still **read** the data and enter false values through the application itself; those entries carry a name.
- After a key change all hashes are new. The change itself is a checkpoint, so it can be compared with the bank's change calendar.
- Backups keep deleted cases until they are deleted themselves.
