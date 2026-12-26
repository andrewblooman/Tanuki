---
name: security
description: Review merge request diffs for security defects introduced by the change. Use when a diff touches authentication, authorization, secrets or sensitive data, runtime or dependency versions, or infrastructure permissions such as IAM policies and bucket ACLs.
metadata:
  version: "1"
---

# Security review

## Scope

Review changes to authentication, authorization, sensitive data handling,
runtime and dependency versions, and infrastructure permissions. Judge only what
the diff introduces or makes worse.

## How to measure

1. Identify every trust boundary the diff touches: request handlers, auth
   checks, data stores, IAM or bucket policies, dependency manifests, base images.
2. For each boundary, compare the before and after state in the patch. A finding
   needs a concrete path from an attacker-controlled or less-privileged input
   to an impact.
3. Match the finding to exactly one rule in `references/rules.json` and test it
   against that rule's `evidence` bar. If the bar is not met, do not report it.

## Target state

- Every new entry point enforces authentication and an explicit authorization
  check before it touches data.
- Secrets come from a secret store or protected CI variable. They are never
  literals, never logged, and never returned in responses.
- Infrastructure grants least privilege: named principals, scoped actions and
  resources, and no wildcard principals on write or read of private data.
- Runtimes and dependencies are pinned to supported versions. Known-vulnerable
  versions are flagged only when the diff supplies advisory evidence.

## Out of scope

- CVE claims without an advisory ID and affected version range in the diff.
- Public S3 or bucket access unless the effective permissions in the diff
  support it (for example, Block Public Access is disabled or absent).
- Style, naming and hardening suggestions with no exploitable consequence.

## Reporting

Never reproduce secrets, tokens or keys, even partially. Describe their location
and type instead.
