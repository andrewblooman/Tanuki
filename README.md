![Tanuki: automated merge request review for GitLab](docs/assets/tanuki-banner.svg)

# Tanuki

![python 3.12](docs/assets/badges/python.svg)
![inference: Amazon Bedrock](docs/assets/badges/inference.svg)
![gateway: LiteLLM](docs/assets/badges/gateway.svg)
![model: gpt-oss-120b](docs/assets/badges/model.svg)
![GitLab Ultimate](docs/assets/badges/gitlab.svg)
![findings: advisory](docs/assets/badges/findings.svg)

Tanuki reviews every merge request on the GitLab instance. It posts inline comments with suggested fixes and a summary, published as a single review with one notification.

Run this directory as a separate private GitLab project named `tanuki`. A GitLab system hook sends merge request events from every project on the instance to the reviewer project's protected default branch. The runner fetches diff data through the GitLab API and never checks out the MR. One HTTPS call to the internal LiteLLM proxy sends the patch and all skills to OpenAI gpt-oss-120b on Amazon Bedrock. No other AI services are used. Confirm your data policy allows sending source code, which may contain secrets, from every repository to that model.

## Setup

1. Push this directory to the root of the reviewer project. In **Settings → General**, set the project avatar to `docs/assets/tanuki-avatar.png`. In **Settings → General → Badges**, add a pipeline badge with link `https://gitlab.example.com/%{project_path}/-/pipelines` and image `https://gitlab.example.com/%{project_path}/badges/%{default_branch}/pipeline.svg`. Protect its default branch, restrict write access to trusted maintainers, disable pipeline variable overrides and use a trusted runner that can reach the LiteLLM proxy. Lock dependencies using your trusted package index before production.
2. As an instance admin, create a service account (GitLab Ultimate) named **Tanuki (automated review)** with username `tanuki-bot`, and give it a personal access token with `api` scope. Set its avatar to `docs/assets/tanuki-avatar.png` so reviewers can recognise its comments. Add the account with the Developer role to every top-level group it should review. Projects outside those groups fail with a 404 in the reviewer job and get no review.
3. In LiteLLM, create a virtual key for the bot, limited to the gpt-oss-120b model alias, with a budget and rate limit.
4. In the reviewer project's protected CI/CD variables, set:
   - `REVIEW_TOKEN`: the service account token (masked and hidden).
   - `BOT_USER_ID`: the service account's numeric user ID.
   - `LLM_BASE_URL`: the proxy's HTTPS URL, for example `https://litellm.internal.example.com`.
   - `LLM_API_KEY`: the LiteLLM virtual key (masked and hidden).
   - `LLM_MODEL`: the model name exposed by the proxy, for example `gpt-oss-120b`.
   - `SKIP_AUTHOR_IDS` (optional): comma-separated numeric user IDs whose MRs Tanuki ignores, for example dependency bots such as Renovate. Find an ID on the user's profile page or with `GET /api/v4/users?username=<name>`. Use IDs, not usernames, because usernames can be renamed. An invalid value fails the job.

   Leave `AUTO_APPROVE` unset.
5. Create a pipeline trigger token in the reviewer project. In **Admin → System hooks**, add a hook with only **Merge request events** selected and SSL verification enabled. Use the following URL, substituting your GitLab host, the **reviewer** project ID, its protected branch and the trigger token. Only admins can see system hooks, but treat the URL as a secret.

       https://gitlab.example.com/api/v4/projects/REVIEWER_ID/ref/main/trigger/pipeline?token=TOKEN

6. Open a test MR in any covered project and check the reviewer pipeline and the MR discussion. Reopening, pushing or changing the target branch triggers a review check. Findings are advisory. Configure independent merge requirements in GitLab.
7. Optional approval: first enable removal of approvals on new commits in every covered project. Set `AUTO_APPROVE` to `true` only if Markdown changes cannot trigger sensitive builds or deployments anywhere on the instance. Approval applies only to MRs that target the project's own default branch. Keep required human approvals separate. To verify, approve an edit to an existing README, then push a code change and confirm the approval resets.

## Artwork

`docs/assets/` holds original artwork: an SVG logo and banner, a 512×512 PNG avatar for GitLab (which does not accept SVG avatars), and static badges stored in the repo so the README makes no calls to outside badge services. The character is a generic tanuki, not GitLab's logo; do not replace it with GitLab's trademarked tanuki artwork.

## How a review appears

Each review works like a Copilot pull request review and sends **one notification**. The bot writes every comment as a GitLab draft note (invisible to others), then publishes them all at once with `draft_notes/bulk_publish`, the same as **Submit review** in the UI. Tanuki checks all draft pages before cleanup and stops if any draft lacks its marker or belongs to another author. Tanuki passes the new draft IDs to `bulk_publish`, but GitLab versions that ignore that list publish every pending draft for the account, so keep the bot account dedicated to Tanuki. This needs a GitLab version with the full Draft Notes API (create, delete, bulk publish). Tanuki checks the target branch, diff version and commit references before drafting and again before publishing. Duplicate events reuse the recorded outcome for that snapshot. A clean review can retry approval without another model call. Older SHA-only summaries suppress repeat reviews and automatic approval for that SHA. With auto-approval on, GitLab also sends its own approval notification.

- **Inline comments.** Each finding becomes a diff comment on the lines it concerns, showing its severity, skill and rule. The model sees the diff with new-file line numbers and anchors each finding to a line range in one hunk, up to 20 lines long.
- **Suggestions.** When the model is confident of a drop-in fix, the comment includes a GitLab suggestion block. Authors can apply it with one click, which creates a commit. Suggestions are dropped if they contain a code fence, a line that GitLab could read as a quick action (`/merge`, `/approve` and so on), or no change.
- **Summary.** One summary comment per SHA gives severity counts and lists any finding that could not be placed inline. That happens when the model's line is outside the diff, or GitLab rejects the position.
- **No repeat comments across pushes.** Each inline comment carries a fingerprint of its file, skill, rule and the commented code with whitespace ignored, plus how many identical snippets come before it in the patch, so repeated code is told apart. Within a review, the same rule on the same code is posted once, however the model words it. Later pushes do not repeat a finding on unchanged code, even if it was re-indented or a neighbouring line changed; the summary counts it as already raised. **Resolving a comment dismisses it**: resolved findings are not raised again. The first review after a fingerprint format change can repeat older findings once. Comments on code that changes are marked outdated by GitLab.

Model text is shown inside a code span, so it cannot trigger mentions, links, images or quick actions. Suggestion blocks are the only model output rendered as code, and a human must apply them.

## Policy and limits

MRs whose author is listed in `SKIP_AUTHOR_IDS` get no review, comment, notification or automatic approval. The author is read from the GitLab API, not the webhook payload. The MR's author decides, so commits a person pushes to a skipped bot's MR are not reviewed either. Skip only accounts whose MRs are reviewed another way.

Skills use the open Agent Skills folder format that OpenAI skills also use. Each `skills/<name>/` folder contains:

- `SKILL.md` has YAML frontmatter with `name`, which must match the folder name in lowercase with hyphens, and `description`, which says what the skill checks and when it applies. The body holds the review instructions in four sections: scope, how to measure, target state and out of scope.
- `references/rules.json` maps each rule ID to `severity` (critical, high, medium or low), `guideline` (what counts as a defect), `target_state` (what good looks like) and `evidence` (what a finding must cite).

Add a folder to extend the review. The bot uses one tool-less call through LiteLLM, so OpenAI's hosted `skill_reference` mounting does not apply. All skills are sent in the prompt every time. The model selects a skill, rule and file. Python validates them and looks up severity. Critical findings appear first. No severity permits automatic approval when there are findings.

Only same-project, non-draft MRs to the project's default branch with zero findings can qualify. The limit is three existing regular README.md (root) or docs/**/*.md files and 30 added plus removed lines. Tanuki fetches approval status before its final snapshot check. Approval includes the reviewed SHA. GitLab can still retarget the MR between that check and approval without changing the SHA. Leave automatic approval disabled unless server-side controls prevent that race. The bot never merges.

The reviewer needs GitLab diff versions with patch_id_sha and complete unified diffs. Binary, unavailable, oversized (over 60,000 serialized characters) or incomplete changes and invalid model output require manual review. Check failed jobs and retry after resolving the cause. The model sees only the patch. It can miss issues or follow malicious text. Use separate dependency scanning for verified CVEs and CI for test execution.

## Operations

GitLab CI runs offline tests on pushes, merge requests and eligible triggers. Only a trigger on the protected default branch can run the review job, after tests pass. Branch and merge request pipelines run unreviewed code, so mark the runner that holds the review job's network access as **Protected** (it then only takes jobs from protected branches) and give branch pipelines a separate, ideally ephemeral, runner. Without a second runner, branch test jobs stay pending. Reviews remain serialised across projects to prevent concurrent draft cleanup and publication.

The reviewer emits JSON lines to the job log. Use `review_started` for the project and MR IDs, `inference_usage` for token counts when supplied, `published` for severity and comment counts, and `review_finished` or `review_failed` for elapsed time. Processing failures include the stage and exception class. Logs omit payloads, source text, URLs and raw exception messages.

GitLab reads and LiteLLM calls get up to three attempts for timeouts, connection failures other than TLS errors, and HTTP 429, 500, 502, 503 or 504. Backoff includes jitter. Numeric Retry-After values up to 30 seconds are honoured. Longer or unsupported values stop retries. Retrying inference may incur additional charges. GitLab writes are attempted once. After a write failure, check the MR and retry the job so Tanuki rechecks published markers and approval state.

Run offline tests with Python 3.10+ and requirements.txt installed using `python -m unittest -v`.

## Model evaluation

Run `python -m evals.runner` for the offline control or `python -m evals.runner --live` to evaluate the configured LiteLLM model on eight synthetic patches. The [evaluation guide](evals/README.md) explains the metrics, cost estimate and limitations. These commands never post to GitLab.
