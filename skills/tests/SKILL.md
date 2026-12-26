---
name: tests
description: Review merge request diffs for changed behaviour that has no matching test in the same diff. Use for any change to executable logic, to name the missing scenario and expected assertion. Ignores prose and formatting changes.
metadata:
  version: "1"
---

# Test coverage review

## Scope

Identify changed behaviour that lacks matching coverage in this diff. Specify the
missing scenario and the expected assertion. Do not assume the repository has no
existing tests, because only the patch is visible. Ignore prose and formatting
changes.

## How to measure

1. List the behaviours the diff adds or changes: new branches, new error paths,
   changed return values and new side effects.
2. For each, look for a test in the diff that exercises it and asserts the
   outcome. A test that only runs the code with no assertion does not count.
3. If a behaviour is uncovered, but the change is small and existing tests
   outside the diff plausibly cover it, do not report it.
4. Match the finding to exactly one rule in `references/rules.json` and test it
   against that rule's `evidence` bar.

## Target state

- Every new or changed behaviour has at least one test with a specific
  assertion on its outcome.
- Security and data-integrity logic has tests for the denial or failure case,
  not only the success case.
- Boundary inputs named in the code (limits, empty collections, nulls) have a
  test at the boundary.
- Tests are deterministic: no reliance on wall-clock time, network or ordering.

## Out of scope

- Coverage percentages and test style.
- Documentation, comments, formatting and config with no runtime behaviour.
