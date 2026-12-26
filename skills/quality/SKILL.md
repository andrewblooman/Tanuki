---
name: quality
description: Review merge request diffs for correctness defects with a concrete consequence. Use for any code change, to check logic, concurrency, resource lifetime, backward compatibility and maintainability. Skips style preferences.
metadata:
  version: "1"
---

# Quality review

## Scope

Check correctness, concurrency, resource lifetime, compatibility and
maintainability. Every finding requires a concrete consequence. Skip style
preferences.

## How to measure

1. For each changed function, state its contract (inputs, outputs, side
   effects) from the surrounding code, then check the new code honours it.
2. Trace edge inputs through the change: empty, null, boundary values, errors
   from callees and concurrent callers.
3. Check that every acquired resource (file, connection, lock, transaction) is
   released on all paths, including errors.
4. Check public interfaces, schemas and stored formats for breaking changes to
   existing callers or data.
5. Match the finding to exactly one rule in `references/rules.json` and test it
   against that rule's `evidence` bar.

## Target state

- Changed behaviour is correct for normal, boundary and error inputs.
- Destructive operations are guarded, scoped and reversible or backed up.
- Resources use scoped lifetimes (context managers, `defer`, `finally`).
- Interface changes are backward compatible or versioned, with migrations.
- New logic is no harder to change than the code around it: no duplicated
  business rules, and no functions that mix unrelated responsibilities.

## Out of scope

- Formatting, naming, import order and other linter territory.
- Rewrites to a preferred pattern when the current code is correct.
- Hypothetical problems with no reachable path in the diff.
