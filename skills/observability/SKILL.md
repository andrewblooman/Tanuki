---
name: observability
description: Review merge request diffs for changes that make production failures harder to detect or diagnose. Use when a diff touches error handling, logging, metrics, traces or labels, to describe which failure or signal would become hard to diagnose.
metadata:
  version: "1"
---

# Observability review

## Scope

Check error paths, traces, metrics, log context and label cardinality. Describe
which failure or signal would become difficult to diagnose.

## How to measure

1. For each new or changed error path, ask: if this fails in production, will
   an operator see it (log, metric, alert or propagated error)?
2. For each new metric or span attribute, check whether its label values come
   from a bounded set. User IDs, request IDs, URLs with parameters and raw
   error strings are unbounded.
3. For each changed log or trace call, check that the request or correlation
   ID and the key identifiers needed to debug it are still present.
4. Match the finding to exactly one rule in `references/rules.json` and test it
   against that rule's `evidence` bar.

## Target state

- Errors are handled, or logged with context and propagated. They are never
  swallowed silently.
- Metric labels and span attributes use bounded values. High-cardinality
  identifiers belong in logs or trace attributes, not metric labels.
- Logs are structured and carry the correlation ID and the identifiers needed to
  reproduce the failure, without secrets or personal data.
- Retries, fallbacks and degraded modes emit a signal when they activate.

## Out of scope

- Log wording and log level preferences, unless the level hides an error.
- Requests for new dashboards or alerts unrelated to the diff.
