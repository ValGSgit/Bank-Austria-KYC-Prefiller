# 0008: Rules read letters; a language model stays optional

Date: 23 Dec 2026 · Status: accepted

## Context

Letters confirming employment say in sentences what a payslip says in boxes. That is where a language model should help most.

## Compared

Two sets of 16 made-up letters with three values each. The first set showed the weaknesses and was used to improve the rules. The second was written before that work and not looked at during it. First run on the second set, 23 Dec 2026:

| Option | Right of 48 | Seconds per letter | Extra size | Licence |
| --- | --- | --- | --- | --- |
| **Rules for sentences** | 45 | under 0.01 | none | — |
| spaCy, small German model | 22 | 0.01 | about 100 MB | MIT |
| spaCy, large German model | 26 | 0.02 | about 600 MB | MIT |

The three misses were then fixed, so the 32 letters are now regression tests, not a measure of unseen text.

SmolLM2-135M, a real language model running locally with llama.cpp, was connected through the application's own safety layer. It answered in the required format every time and got none of the values right. It was the only one that could be downloaded in the test environment and is far too small for German documents, so this says nothing about larger models.

## Decision

- Rules read letters. Everything they take from a sentence goes to a person, whatever the test says.
- The language model layer stays, switched off.
- Before switching it on, a candidate must beat the rules: `python -m scripts.compare_models URL MODEL`.

Candidates to try first, all Apache-2.0, about 3 GB of memory and no GPU: Granite 4.2 3B, Ministral 3 3B, Qwen3.5 2B. They were chosen from published comparisons, not tested here.

## Consequences

- No model licence, no GPU and no model approval process are needed to start.
- Unusual letters leave fields empty. Staff fill them in, and each one can become a new test case.
