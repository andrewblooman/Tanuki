# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Tanuki: a GitLab merge request reviewer that runs as a CI job in its own project. A GitLab **system hook** sends merge request events from every project on the instance to this project's pipeline trigger. `review.py` fetches the MR diff through the GitLab API (it never checks out MR code), sends it to gpt-oss-120b on Amazon Bedrock through an internal **LiteLLM proxy** (an OpenAI-compatible HTTPS endpoint with an API key), and posts an inline review. No other AI services are used, and the OpenAI hosted skills API does not apply.

## Commands

```bash
python3.14 -m venv .venv && .venv/bin/pip install -r requirements.txt
python3.14 -m unittest -v                                   # all tests (offline, everything mocked)
python3.14 -m unittest test_review.ReviewTests.test_suggestion   # single test
```

CI (`.gitlab-ci.yml`) runs `python -m unittest` and then `python review.py` on `python:3.12-slim`, for pushes, merge requests and eligible triggers. Only triggers on the protected default branch can run the serialised review job after tests pass. There is no linter or build step.

Runtime env vars: `TRIGGER_PAYLOAD` (set by GitLab), `CI_API_V4_URL`, `REVIEW_TOKEN`, `BOT_USER_ID`, `LLM_BASE_URL` (must be https), `LLM_API_KEY`, `LLM_MODEL`, optional `AUTO_APPROVE=true` and `SKIP_AUTHOR_IDS` (comma-separated numeric user IDs; invalid values raise before any API call).

## Architecture (all in `review.py`)

Flow: `run()` → `main()` → `review()` → `snapshot()` → `load_skills()` → `prepare()` + `infer()` → `validate()` → `publish()` → optional approval.

- **Event filtering (`main`)**: only `merge_request` events with action open/reopen/update, and update with `oldrev` (a new commit) or a target branch change. The payload only selects which MR to review; MR state and SHA are always re-read from the API, and the review stops if the head SHA changes while it runs. `review()` returns `skipped_author` before any model call or write when the MR author (from the API, not the payload) is in `SKIP_AUTHOR_IDS`.
- **Diff snapshot (`snapshot`)**: polls MR `versions` until the version for the SHA is `collected` with `patch_id_sha`, then returns the whole version. `base/start/head_commit_sha` from it are needed for inline positions. Collapsed, too-large, incomplete or over-60,000-character diffs raise an error and lead to a "review incomplete" note.
- **Skills**: `skills/<name>/SKILL.md` (Agent Skills format: YAML frontmatter `name` must equal the folder name, plus `description`; markdown body) and `skills/<name>/references/rules.json` (rule ID → `severity`, `guideline`, `target_state`, `evidence`). `load_skill` validates the format strictly. `quality`, `security`, `tests` and `observability` are required. All skills are sent in every prompt; there is no tool use or progressive disclosure.
- **Model I/O**: `parse_diff` gives every diff line its new-file line number, both for the prompt and for mapping lines to GitLab positions. The model must return exactly `{"findings": [...]}`, each finding with exactly `skill, rule, path, line, end_line, detail, suggestion`. Badly formed output fails the whole review, which fails closed. A finding with a bad line anchor (outside the diff, across hunks, or more than 20 lines) is kept but `anchored=False`, and goes into the summary instead.
- **Publishing (`publish`)**: posts one review with **one notification**. It stops on unrelated drafts, deletes only marked bot drafts, creates one draft note per anchored finding (with `position`) plus a summary draft, then calls `draft_notes/bulk_publish`. A `400` on a draft's position moves that finding to the summary.
- **Idempotency markers** (hidden HTML comments, matched only in notes written by `BOT_USER_ID`):
  - `<!-- tanuki:review:{key}:{outcome} -->` records clean or findings for the diff version, commit references and target branch. Only clean reviews can retry approval. Legacy `<!-- tanuki:{sha} -->` markers suppress review and approval for that SHA.
  - `<!-- tanuki:finding:{fp} -->` on inline notes: `fingerprint()` hashes path, skill, rule, the whitespace-stripped code and how many identical snippets precede it in the patch (not line numbers or neighbouring lines). `validate()` drops a second finding with the same rule on the same code. Resolved notes still suppress a finding: resolving is how developers dismiss one, so do not filter on `resolved`.

  Renaming these markers makes the bot forget its previous comments.
- **Auto-approval**: only with `AUTO_APPROVE=true`, zero findings, a same-project (not fork), non-draft MR targeting the project's own default branch (fetched from the API), and `low_impact()` true (at most 3 existing `README.md`/`docs/**/*.md` files, 30 changed lines, no mode, rename or new or deleted file changes). Approval is bound to the SHA. Before drafting, before publishing and after checking approval status, `snapshot_is_current()` re-reads the MR and checks that the latest version ID and `diff_refs` (base, start and head) still match the reviewed version, and that the target branch is unchanged. A matching head SHA alone is not enough: retargeting an MR keeps the SHA but changes the diff, and can still happen between the final check and approval.

## Security invariants (keep these when editing)

- Model output is untrusted. `untrusted()` collapses it into a single code span, which blocks mentions (`@all`), links, images and quick actions. Do not render `detail` as plain markdown.
- `suggestion_block()` drops a suggestion that contains a code fence, a line matching `QUICK_ACTION` (`^\s*/\w`; the bot's quick actions would run with its permissions), or no change.
- HTTP calls use `allow_redirects=False`. The LiteLLM URL must be https. `GitLab.request` returns `None` for empty `204` replies (from `DELETE` and `bulk_publish`).

## Tests

`test_review.py` drives `review.review()` with a fake `api(path, method=None, **data)` that records non-GET calls in `self.posts`. Helpers: `finding(**overrides)` builds a valid model finding, and `published()` asserts the last call was `bulk_publish` and returns the draft note bodies. `infer` is patched in review tests. `SkillLoaderTests.test_repository_skills_valid` loads the real `skills/` folder, so edits to skill files are checked by the test suite.

## Assets

`docs/assets/` holds original artwork (logo and banner SVGs, a 512px avatar PNG, static badge SVGs referenced by the README). The character is deliberately not GitLab's trademarked tanuki logo.
