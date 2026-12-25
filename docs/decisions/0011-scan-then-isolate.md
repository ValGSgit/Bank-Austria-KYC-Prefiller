# 0011: Scan every upload, then open it in a container without a network

Date: 25 Dec 2026 · Status: accepted

## Context

Hostile documents are the main way in. Until now they were opened by a separate process under the same account, and no virus scanner looked at them.

## Compared: virus scan

| Option | For | Against |
| --- | --- | --- |
| ICAP | Standard; most commercial scanners speak it, so the bank can keep its own | Servers interpret it differently |
| ClamAV's own protocol | Free, simple, tested here | One product only |
| ClamAV inside our container | Nothing to connect | GPL licence in our image; daily signature updates become our job |

## Compared: isolation

| Option | For | Against |
| --- | --- | --- |
| Container without a network, reached through a Unix socket | No key, no database, no way out; limits on memory, processor and processes; every server can run it | Two containers to run |
| Container reached over a local network | Usual | Has a network, so it needs firewall rules |
| Bubblewrap around the process | No container needed | Needs rights many servers do not give, LGPL |
| A virtual machine per document (Firecracker, gVisor) | Strongest | Needs special hosts; can be put under this container later |

## Decision

ICAP over TLS first, ClamAV's socket as the free alternative. The reader runs alone in a container with `network_mode: none`, read-only, without privileges. Inside, every request still gets a process of its own.

## Consequences

- Without a clear answer from the scanner nothing is accepted. The start is refused if it misses the EICAR test file, also in an archive of the largest accepted size.
- Testing with a real ICAP server changed the code twice: it returns large clean files instead of saying "unchanged", and with its usual settings it skips files over 5 MB and calls them clean.
- The container shares the host's kernel. A hole in the kernel could still be used to get out.
- In a pilot without containers the reader remains a process, as before.
