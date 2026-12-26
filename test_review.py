import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import review

SHA = "a" * 40


def finding(**overrides):
    return dict(dict(skill="tests", rule="missing_behavior_test", path="README.md",
                     line=1, end_line=1, detail="example", suggestion=""), **overrides)


@patch.dict("os.environ", BOT_USER_ID="7")
class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.file = dict(old_path="README.md", new_path="README.md",
                         a_mode="100644", b_mode="100644", new_file=False,
                         renamed_file=False, deleted_file=False,
                         diff="@@ -1 +1 @@\n-old\n+new")
        self.mr = dict(sha=SHA, state="opened", source_project_id=1,
                       draft=False, target_branch="main",
                       diff_refs=dict(base_sha="b" * 40, start_sha="c" * 40, head_sha=SHA))
        self.version = dict(id=3, head_commit_sha=SHA, base_commit_sha="b" * 40,
                            start_commit_sha="c" * 40, state="collected", real_size="1",
                            diffs=[self.file], patch_id_sha="patch")
        self.notes = []
        self.posts = []
        self.reject_inline = False
        self.drafts = []
        self.versions = [dict(id=3, head_commit_sha=SHA)]
        self.model = Mock(return_value={"findings": []})

    def api(self, path="", method=None, **data):
        if method == "DELETE":
            self.posts.append(("DELETE " + path, data))
            return
        if data or method == "POST":
            if path == "/draft_notes" and "position" in data and self.reject_inline:
                raise review.requests.HTTPError(response=Mock(status_code=400))
            self.posts.append((path, data))
            return {"id": len(self.posts)}
        if path.startswith("/notes?"):
            return self.notes
        if path.startswith("/draft_notes?"):
            start = (int(path.split("page=")[-1]) - 1) * 100
            return self.drafts[start:start + 100]
        return {"": self.mr, "/versions": self.versions,
                f"/versions/{self.version['id']}": self.version, "/approvals": {"approved_by": []}}[path]

    def run_review(self, enabled=True, skip_authors=frozenset()):
        with patch.object(review, "infer", self.model):
            return review.review(self.api, SHA, 1, "main" if enabled else None,
                                 skip_authors=skip_authors)

    def test_skipped_author_gets_nothing(self):
        self.mr["author"] = dict(id=99)
        self.assertEqual(self.run_review(skip_authors=frozenset({99, 100})), "skipped_author")
        self.model.assert_not_called()
        self.assertFalse(self.posts)

    def test_other_authors_still_reviewed(self):
        self.mr["author"] = dict(id=5)
        self.run_review(skip_authors=frozenset({99}))
        self.model.assert_called_once()
        self.assertEqual(self.posts[-1], ("/approve", {"sha": SHA}))

    def paths(self):
        return [p for p, _ in self.posts]

    def published(self):
        """Draft bodies in the order they were created, checking they were published."""
        self.assertEqual(self.paths()[-1], "/draft_notes/bulk_publish")
        return [d["note"] for p, d in self.posts if p == "/draft_notes"]

    def test_approval_bound_to_sha(self):
        self.run_review()
        self.assertEqual(self.posts[-1], ("/approve", {"sha": SHA}))

    def test_disabled(self):
        self.run_review(False)
        self.assertEqual(self.paths(), ["/draft_notes", "/draft_notes/bulk_publish"])
        self.assertIn("No findings", self.published()[0])

    def test_inline_comment(self):
        self.model.return_value = {"findings": [finding(detail="example\n/close @all")]}
        self.run_review()
        self.assertEqual(self.paths(), ["/draft_notes", "/draft_notes", "/draft_notes/bulk_publish"])
        inline = self.posts[0][1]
        self.assertEqual(inline["position"], dict(
            position_type="text", base_sha="b" * 40, start_sha="c" * 40, head_sha=SHA,
            old_path="README.md", new_path="README.md", new_line=1))
        self.assertIn("**MEDIUM** · tests / missing_behavior_test", inline["note"])
        self.assertIn("` example /close @all `", inline["note"])
        self.assertNotIn("\n/close", inline["note"])
        self.assertNotIn("suggestion", inline["note"])
        self.assertIn("1 posted as inline comments", self.published()[1])

    def test_leftover_drafts_cleared_first(self):
        self.drafts = [dict(id=i, author_id=7, note=f"<!-- tanuki:{SHA} -->") for i in range(101)]
        self.run_review(False)
        self.assertEqual(self.paths()[:101], [f"DELETE /draft_notes/{i}" for i in range(101)])
        self.assertEqual(self.posts[-1][1]["ids"], [102])

    def test_mixed_drafts_stop_before_any_write(self):
        owned = dict(id=1, author_id=7, note="<!-- tanuki:finding:0123456789abcdef -->")
        for other in (dict(owned, author_id=8), dict(owned, note="manual draft")):
            self.drafts = [owned] * 100 + [other]
            with self.assertRaisesRegex(RuntimeError, "Unrelated draft"):
                self.run_review()
            self.assertFalse(self.posts)

    def test_duplicate_model_finding_once(self):
        self.model.return_value = {"findings": [finding(), finding()]}
        self.run_review(False)
        inline, summary = self.published()
        self.assertIn("**1 finding** (", summary)
        self.assertEqual(self.posts[-1][1]["ids"], [1, 2])

    def test_same_code_different_context(self):
        self.file["diff"] = "@@ -0,0 +1,4 @@\n+first\n+call\n+second\n+call"
        self.model.return_value = {"findings": [finding(line=2, end_line=2)]}
        self.run_review(False)
        self.notes = [dict(body=self.published()[0], author=dict(id=7))]
        self.posts.clear()
        self.model.return_value = {"findings": [finding(line=4, end_line=4)]}
        self.run_review(False)
        self.assertEqual(len(self.published()), 2)

    def test_identical_windows_keep_distinct_occurrences(self):
        self.file["diff"] = "@@ -0,0 +1,6 @@\n" + "+a\n+call\n+b\n" * 2
        self.model.return_value = {"findings": [finding(line=i, end_line=i) for i in (2, 5)]}
        self.run_review(False)
        first, second, summary = self.published()
        self.assertNotEqual(first, second)

    def test_resolved_finding_stays_dismissed(self):
        self.model.return_value = {"findings": [finding()]}
        self.run_review(False)
        self.notes = [dict(body=self.published()[0], author=dict(id=7), resolved=True)]
        self.posts.clear()
        self.run_review(False)
        [summary] = self.published()
        self.assertIn("1 already raised", summary)

    def test_reindent_or_neighbour_edit_not_reposted(self):
        self.file["diff"] = "@@ -0,0 +1,3 @@\n+a\n+call\n+b"
        self.model.return_value = {"findings": [finding(line=2, end_line=2)]}
        self.run_review(False)
        self.notes = [dict(body=self.published()[0], author=dict(id=7))]
        self.file["diff"] = "@@ -0,0 +1,4 @@\n+a\n+inserted\n+    call\n+B"
        self.model.return_value = {"findings": [finding(line=3, end_line=3)]}
        self.posts.clear()
        self.run_review(False)
        [summary] = self.published()
        self.assertIn("1 already raised", summary)

    def test_same_code_reworded_finding_once(self):
        self.model.return_value = {"findings": [finding(detail="one"), finding(detail="two")]}
        self.run_review(False)
        inline, summary = self.published()
        self.assertIn("**1 finding** (", summary)

    def test_suggestion(self):
        self.model.return_value = {"findings": [finding(suggestion="newer\n")]}
        self.run_review()
        self.assertTrue(self.published()[0].endswith("```suggestion:-0+0\nnewer\n```"))

    def test_unsafe_or_noop_suggestions_dropped(self):
        for text in ("/merge", "  /approve", "a\n```\n/close", "new"):
            with self.subTest(text=text):
                self.posts.clear()
                self.model.return_value = {"findings": [finding(suggestion=text)]}
                self.run_review()
                self.assertNotIn("```suggestion", self.published()[0])

    def test_multiline_context_anchor(self):
        self.file["diff"] = "@@ -4,3 +4,4 @@\n a\n-b\n+B\n+C\n d"
        self.model.return_value = {"findings": [finding(line=5, end_line=7, suggestion="X\nY\nZ")]}
        self.run_review()
        inline = self.posts[0][1]
        self.assertEqual((inline["position"]["new_line"], inline["position"]["old_line"]), (7, 6))
        self.assertIn("```suggestion:-2+0\nX\nY\nZ\n```", inline["note"])

    def test_bad_anchor_goes_to_summary(self):
        self.model.return_value = {"findings": [finding(line=99, end_line=99, detail="far away")]}
        self.run_review()
        [body] = self.published()
        self.assertIn("1 not tied to a diff line", body)
        self.assertIn("README.md — far away", body)

    def test_rejected_position_goes_to_summary(self):
        self.reject_inline = True
        self.model.return_value = {"findings": [finding()]}
        self.run_review()
        [body] = self.published()
        self.assertIn("1 not tied to a diff line", body)

    def test_repeated_finding_not_reposted(self):
        self.model.return_value = {"findings": [finding()]}
        self.run_review(False)
        inline = self.published()[0]
        self.posts.clear()
        self.notes = [dict(body=inline, author=dict(id=7))]
        self.run_review(False)
        [body] = self.published()
        self.assertIn("1 already raised", body)

    def test_already_reviewed_sha(self):
        self.notes = [dict(body=f"<!-- tanuki:{SHA} -->", author=dict(id=7))]
        self.model.return_value = {"findings": [finding()]}
        self.run_review()
        self.model.assert_not_called()
        self.assertFalse(self.posts)

    def remember_review(self):
        self.notes = [dict(body=body, author=dict(id=7)) for body in self.published()]
        self.posts.clear()
        self.model.reset_mock()

    def test_repeat_cannot_override_findings(self):
        self.model.return_value = {"findings": [finding()]}
        self.run_review()
        self.remember_review()
        self.model.return_value = {"findings": []}
        self.run_review()
        self.model.assert_not_called()
        self.assertFalse(self.posts)

    def test_retry_after_approval_failure(self):
        api = self.api

        def fail_approval(path="", **data):
            if path == "/approve":
                raise review.requests.Timeout()
            return api(path, **data)

        with patch.object(self, "api", fail_approval), self.assertRaises(review.requests.Timeout):
            self.run_review()
        self.remember_review()
        self.run_review()
        self.model.assert_not_called()
        self.assertEqual(self.paths(), ["/approve"])

    def test_new_version_same_head_gets_fresh_review(self):
        self.run_review(False)
        self.remember_review()
        self.version["id"] = self.versions[0]["id"] = 4
        self.model.return_value = {"findings": [finding()]}
        self.run_review()
        self.model.assert_called_once()
        self.assertEqual(len(self.published()), 2)

    def change_target_on_request(self, trigger):
        api = self.api

        def retarget(path="", **data):
            if path == trigger:
                self.mr["target_branch"] = "release"
            return api(path, **data)

        self.api = retarget

    def test_retarget_while_drafting_blocks_publication(self):
        self.change_target_on_request("/draft_notes")
        self.run_review()
        self.assertEqual(self.paths(), ["/draft_notes"])

    def test_retarget_during_approval_lookup(self):
        self.change_target_on_request("/approvals")
        self.run_review()
        self.assertEqual(self.paths(), ["/draft_notes", "/draft_notes/bulk_publish"])

    def test_other_authors_markers_ignored(self):
        self.notes = [dict(body=f"<!-- tanuki:{SHA} -->", author=dict(id=8))]
        self.run_review(False)
        self.assertEqual(len(self.published()), 1)

    def change_during_review(self, **changes):
        """Simulate the MR changing while the model runs; the API returns fresh objects."""
        def infer(*args):
            self.mr = dict(self.mr, **changes)
            return {"findings": []}
        self.model.side_effect = infer

    def test_retarget_during_review_blocks_approval(self):
        # Reviewed against "feature", retargeted to the default branch mid-review.
        self.mr["target_branch"] = "feature"
        self.change_during_review(target_branch="main")
        self.run_review()
        self.assertFalse(self.posts)

    def test_diff_change_before_approval_blocks_it(self):
        refs = self.mr["diff_refs"]
        for changes in (dict(diff_refs=dict(refs, base_sha="x" * 40)),
                        dict(diff_refs=dict(refs, start_sha="x" * 40)),
                        dict(diff_refs={}), dict(draft=True), dict(target_branch="other")):
            with self.subTest(changes=changes):
                self.setUp()
                self.change_during_review(**changes)
                self.run_review()
                self.assertNotIn("/approve", self.paths())

    def test_new_version_before_approval_blocks_it(self):
        self.model.side_effect = lambda *a: (self.versions.insert(0, dict(id=4, head_commit_sha=SHA)),
                                             {"findings": []})[1]
        self.run_review()
        self.assertFalse(self.posts)

    def test_finding_blocks_approval(self):
        self.model.return_value = {"findings": [finding()]}
        self.run_review()
        self.assertNotIn("/approve", self.paths())

    def test_invalid_model_response(self):
        for result in ({"findings": None}, {"findings": [finding(line="1")]},
                       {"findings": [finding(path="other.py")]}):
            with self.subTest(result=result):
                self.posts.clear()
                self.model.return_value = result
                with self.assertRaises(RuntimeError):
                    self.run_review()
                self.assertIn("incomplete", self.posts[0][1]["body"])

    def test_truncated(self):
        self.version["real_size"] = "2"
        with self.assertRaises(RuntimeError):
            self.run_review()
        self.model.assert_not_called()

    def test_stale(self):
        def change_head(*args):
            self.mr["sha"] = "b" * 40
            return {"findings": []}
        self.model.side_effect = change_head
        self.run_review()
        self.assertFalse(self.posts)

    def test_exclusions(self):
        for changes in (dict(new_path="app.py", old_path="app.py"), dict(new_file=True),
                        dict(b_mode="120000"), dict(diff="@@ @@\n" + "+x\n" * 31)):
            self.assertFalse(review.low_impact([self.file | changes]))

    def test_fork(self):
        self.mr["source_project_id"] = 2
        self.run_review()
        self.assertNotIn("/approve", self.paths())

    def test_non_default_branch_not_approved(self):
        self.mr["target_branch"] = "release"
        self.run_review()
        self.assertNotIn("/approve", self.paths())

    def test_unknown_rule(self):
        self.model.return_value = {"findings": [finding(rule="made_up")]}
        with self.assertRaises(RuntimeError):
            self.run_review()
        self.assertIn("incomplete", self.posts[0][1]["body"])


class DiffTests(unittest.TestCase):
    def test_git_line_boundaries(self):
        for ending in ("", "\n", "\r\n"):
            diff = "@@ -0,0 +1,2 @@\r\n+one\u2028+part\r\n+two" + ending
            lines, _ = review.parse_diff(diff)
            self.assertEqual(lines, {1: (None, "one\u2028+part", 0), 2: (None, "two", 0)})

    def test_numbering(self):
        lines, numbered = review.parse_diff("@@ -4,3 +4,4 @@\n a\n-b\n+B\n+C\n d\n\\ No newline")
        self.assertEqual(lines, {4: (4, "a", 0), 5: (None, "B", 0), 6: (None, "C", 0),
                                 7: (6, "d", 0)})
        self.assertEqual(numbered.splitlines()[1:5],
                         ["     4  a", "       -b", "     5 +B", "     6 +C"])

    def test_span_across_hunks_not_anchored(self):
        file = dict(new_path="a.py", old_path="a.py",
                    diff="@@ -1 +1 @@\n+x\n@@ -2 +2 @@\n+y")
        result = {"findings": [finding(path="a.py", line=1, end_line=2)]}
        rows = review.validate(result, [file], review.load_skills())
        self.assertFalse(rows[0]["anchored"])


class SkillLoaderTests(unittest.TestCase):
    RULE = dict(severity="high", guideline="g", target_state="t", evidence="e")

    def make(self, root, name="demo", frontmatter=None, body="Do things.", rules=None):
        folder = Path(root) / name
        (folder / "references").mkdir(parents=True)
        frontmatter = frontmatter if frontmatter is not None else (
            f"name: {name}\ndescription: Demo skill. Use for tests.")
        (folder / "SKILL.md").write_text(f"---\n{frontmatter}\n---\n{body}\n")
        (folder / "references" / "rules.json").write_text(
            json.dumps(rules if rules is not None else {"r": self.RULE}))
        return folder

    def test_repository_skills_valid(self):
        skills = review.load_skills()
        self.assertEqual(set(skills), {"quality", "security", "tests", "observability"})
        for skill in skills.values():
            self.assertTrue(skill["description"] and skill["instructions"])

    def test_valid_skill(self):
        with tempfile.TemporaryDirectory() as root:
            skill = review.load_skill(self.make(root))
        self.assertEqual(skill["rules"]["r"]["severity"], "high")
        self.assertEqual(skill["instructions"], "Do things.")

    def test_invalid_skills(self):
        cases = [
            dict(frontmatter="name: other\ndescription: d"),
            dict(frontmatter="name: Demo\ndescription: d", name="Demo"),
            dict(frontmatter="name: demo"),
            dict(frontmatter="name: demo\ndescription: " + "x" * 1025),
            dict(body=""),
            dict(rules={}),
            dict(rules={"r": dict(self.RULE, severity="urgent")}),
            dict(rules={"r": dict(self.RULE, target_state="")}),
            dict(rules={"r": {"severity": "high"}}),
        ]
        for case in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as root:
                with self.assertRaises(ValueError):
                    review.load_skill(self.make(root, **case))

    def test_missing_required(self):
        with tempfile.TemporaryDirectory() as root:
            self.make(root, "quality")
            with self.assertRaises(ValueError):
                review.load_skills(Path(root))


@patch.dict("os.environ", LLM_BASE_URL="https://litellm.example.com/",
            LLM_API_KEY="sk-test", LLM_MODEL="gpt-oss-120b")
class InferTests(unittest.TestCase):
    def reply(self, finish="stop", content='{"findings": []}'):
        return Mock(is_redirect=False, status_code=200, json=Mock(return_value={
            "choices": [{"finish_reason": finish, "message": {"content": content}}]}))

    def test_calls_litellm_proxy(self):
        with patch.object(review.requests, "post", return_value=self.reply()) as post:
            self.assertEqual(review.infer([], {}), {"findings": []})
        url, kwargs = post.call_args[0][0], post.call_args[1]
        self.assertEqual(url, "https://litellm.example.com/v1/chat/completions")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer sk-test")
        self.assertEqual(kwargs["json"]["model"], "gpt-oss-120b")
        self.assertFalse(kwargs["allow_redirects"])

    @patch("review.time.sleep")
    def test_inference_timeout_then_success(self, sleep):
        reply = self.reply()
        reply.json.return_value["usage"] = {"prompt_tokens": 12, "completion_tokens": "private"}
        with patch.object(review.requests, "post", side_effect=[review.requests.Timeout(), reply]), \
                self.assertLogs(level="INFO") as logs:
            self.assertEqual(review.infer([], {}), {"findings": []})
        sleep.assert_called_once()
        self.assertEqual(json.loads(logs.records[-1].message),
                         {"event": "inference_usage", "prompt_tokens": 12})

    def test_rejects_plain_http(self):
        with patch.dict("os.environ", LLM_BASE_URL="http://litellm.example.com"), \
                patch.object(review.requests, "post") as post:
            with self.assertRaises(ValueError):
                review.infer([], {})
        post.assert_not_called()

    def test_truncated_response(self):
        with patch.object(review.requests, "post", return_value=self.reply("length")):
            with self.assertRaises(ValueError):
                review.infer([], {})


class MainTests(unittest.TestCase):
    def test_failure_logs_no_exception_text(self):
        with patch.object(review, "main", side_effect=ValueError("secret")), \
                self.assertLogs(level="INFO") as logs, self.assertRaises(SystemExit) as exit:
            review.run()
        self.assertEqual(exit.exception.code, 1)
        self.assertNotIn("secret", str(logs.output))
        self.assertEqual(json.loads(logs.records[0].message)["event"], "review_failed")

    def test_finished_log(self):
        with patch.object(review, "main", return_value="stale"), self.assertLogs(level="INFO") as logs:
            review.run()
        self.assertEqual(json.loads(logs.records[0].message)["outcome"], "stale")

    def test_any_project_is_reviewed(self):
        event = {"object_kind": "merge_request", "object_attributes": {
            "target_project_id": 42, "iid": 5, "action": "open",
            "last_commit": {"id": SHA}}}
        with tempfile.NamedTemporaryFile("w", suffix=".json") as payload:
            json.dump(event, payload)
            payload.flush()
            with patch.dict("os.environ", TRIGGER_PAYLOAD=payload.name,
                            CI_API_V4_URL="https://gitlab.example.com/api/v4",
                            REVIEW_TOKEN="t"), \
                    patch.object(review, "review") as run:
                review.main()
                event["object_attributes"]["action"] = "update"
                for changes, calls in (({}, 1), ({"target_branch": {"current": "main"}}, 2)):
                    payload.seek(0)
                    payload.truncate()
                    json.dump(dict(event, changes=changes), payload)
                    payload.flush()
                    review.main()
                    self.assertEqual(run.call_count, calls)
        api, sha, project, branch = run.call_args[0]
        self.assertEqual((sha, project, branch), (SHA, 42, None))
        self.assertTrue(api.url.endswith("/projects/42/merge_requests/5"))


@patch.dict("os.environ", CI_API_V4_URL="https://gitlab.example.com/api/v4", REVIEW_TOKEN="t")
class GitLabClientTests(unittest.TestCase):
    @patch("review.time.sleep")
    def test_rate_limit_waits_then_recovers(self, sleep):
        limited = review.requests.Response()
        limited.status_code = 429
        limited.headers["Retry-After"] = "5"
        ok = Mock(is_redirect=False, content=b"[]")
        ok.json.return_value = []
        with patch.object(review.requests, "request", side_effect=[limited, ok]):
            self.assertEqual(review.GitLab(1, 2)("/versions"), [])
        sleep.assert_called_once_with(5)

    @patch("review.time.sleep")
    def test_read_retry_limit(self, sleep):
        with patch.object(review.requests, "request", side_effect=review.requests.Timeout()) as send:
            with self.assertRaises(review.requests.Timeout):
                review.GitLab(1, 2)()
        self.assertEqual(send.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_no_retry_for_writes_or_permanent_errors(self):
        for method, status in (("POST", 503), ("DELETE", 502), ("GET", 403), ("GET", 429)):
            response = review.requests.Response()
            response.status_code = status
            response.headers["Retry-After"] = "120" if status == 429 else "1"
            with self.subTest(method=method, status=status), \
                    patch.object(review.requests, "request", return_value=response) as send:
                with self.assertRaises(review.requests.HTTPError):
                    review.GitLab(1, 2)("/draft_notes", method=method)
                send.assert_called_once()

    def test_methods_and_empty_responses(self):
        reply = Mock(is_redirect=False, content=b"")
        with patch.object(review.requests, "request", return_value=reply) as request:
            api = review.GitLab(1, 2)
            self.assertIsNone(api("/draft_notes/bulk_publish", method="POST"))
            self.assertIsNone(api("/draft_notes/5", method="DELETE"))
        calls = [(c.args[0], c.args[1], c.kwargs["json"]) for c in request.call_args_list]
        base = "https://gitlab.example.com/api/v4/projects/1/merge_requests/2"
        self.assertEqual(calls, [("POST", base + "/draft_notes/bulk_publish", None),
                                 ("DELETE", base + "/draft_notes/5", None)])


class SkipAuthorTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(review.skip_author_ids(None), frozenset())
        self.assertEqual(review.skip_author_ids(""), frozenset())
        self.assertEqual(review.skip_author_ids(" 12, 34 ,,56 "), frozenset({12, 34, 56}))

    def test_invalid_values_rejected(self):
        for value in ("renovate-bot", "12;34", "-5", "1.5", "٣", "1" * 13):
            with self.subTest(value=value), self.assertRaises(ValueError):
                review.skip_author_ids(value)

    def test_main_passes_ids_and_fails_before_api_calls(self):
        event = {"object_kind": "merge_request", "object_attributes": {
            "target_project_id": 42, "iid": 5, "action": "open", "last_commit": {"id": SHA}}}
        with tempfile.NamedTemporaryFile("w", suffix=".json") as payload:
            json.dump(event, payload)
            payload.flush()
            env = dict(TRIGGER_PAYLOAD=payload.name, REVIEW_TOKEN="t",
                       CI_API_V4_URL="https://gitlab.example.com/api/v4")
            with patch.dict("os.environ", env, SKIP_AUTHOR_IDS="7, 8"), \
                    patch.object(review, "review") as run:
                review.main()
            self.assertEqual(run.call_args.kwargs["skip_authors"], frozenset({7, 8}))
            with patch.dict("os.environ", env, SKIP_AUTHOR_IDS="renovate"), \
                    patch.object(review.requests, "request") as request, \
                    patch.object(review, "review") as run:
                with self.assertRaises(ValueError):
                    review.main()
            request.assert_not_called()
            run.assert_not_called()
