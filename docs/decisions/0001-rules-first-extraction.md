# 0001: Rules first, one LLM layer, every value traced to a line

Date: 21 Dec 2026 · Status: accepted

## Context

KYC data is sensitive, staff must be able to check and edit every value, and it is not yet known whether the bank allows an LLM on customer data. The work at UNIQA showed that most structured values in standard documents can be recovered with plain rules, and that output is easier to trust when only one layer may call a model.

## Decision

- Extraction runs rules first; the `LLMExtractor` is the only component that may call a model, and only for fields the rules missed.
- Every candidate, from rules or LLM, must point at a document, page and line.
- The pipeline is split into read, extract, and check-and-map, each testable alone.

## Consequences

- The MVP works with no LLM at all, so it can be demoed before the bank decides on AI services.
- New document types need new rules; the golden tests show the effect of each change.
- If the LLM is approved, it fills gaps without changing how values are reviewed.
