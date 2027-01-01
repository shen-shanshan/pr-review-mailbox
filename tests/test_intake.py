import unittest

from helpers import REVIEWER, SETTINGS, bot_comment, form_body, issue, pr
from mailbox.intake import RequestIssue, decide, marker, owned_refs
from mailbox.refs import PRRef
from mailbox.status import compute_status

A = PRRef("vllm-project/vllm", 100)
B = PRRef("Inferact/amd-kernels", 7)
CREATED = "2026-12-20T00:00:00Z"


def req(number, prs_text, comments=(), created=CREATED, user="bob"):
    raw = issue(number, form_body(prs_text, "please"), user=user, created=created)
    return RequestIssue.from_api(raw, list(comments), SETTINGS)


def run(issues, prs):
    owner = owned_refs(issues, prs, SETTINGS)
    status = {r: compute_status(p, REVIEWER) for r, p in prs.items() if p}
    queued = sorted(r for r, s in status.items() if s == "queued")
    positions = {r: i + 1 for i, r in enumerate(queued)}
    return {i.number: decide(i, owner, prs, status, positions, len(queued), SETTINGS)
            for i in issues}


class IntakeTest(unittest.TestCase):
    def test_accept_new_request(self):
        prs = {A: pr(100), B: pr(7, repo=B.repo)}
        d = run([req(1, f"{A.url}\nInferact/amd-kernels#7")], prs)[1]
        self.assertIn(marker("ack", str(A)), d.body)
        self.assertIn(marker("ack", str(B)), d.body)
        self.assertIn("@bob", d.body)
        self.assertIn("in the queue", d.body)
        self.assertEqual(d.labels, ["repo:amd-kernels", "repo:vllm"])
        self.assertIsNone(d.close_reason)

    def test_repo_name_case_is_normalized(self):
        prs = {A: pr(100)}
        d = run([req(1, "VLLM-Project/vllm#100")], prs)[1]
        self.assertEqual(d.accepted, [A])

    def test_idempotent_after_ack(self):
        prs = {A: pr(100)}
        acked = bot_comment(marker("ack", str(A)))
        d = run([req(1, str(A), [acked])], prs)[1]
        self.assertIsNone(d.body)
        self.assertIsNone(d.close_reason)

    def test_forged_marker_is_ignored(self):
        prs = {A: pr(100)}
        forged = bot_comment(marker("ack", str(A)), user_type="User", association="NONE")
        d = run([req(1, str(A), [forged])], prs)[1]
        self.assertIn(marker("ack", str(A)), d.body)

    def test_duplicate_closes_later_issue(self):
        prs = {A: pr(100)}
        first = req(1, str(A), created="2026-12-01T00:00:00Z")
        second = req(2, A.url, created="2026-12-05T00:00:00Z")
        out = run([second, first], prs)
        self.assertEqual(out[1].accepted, [A])
        self.assertEqual(out[2].close_reason, "duplicate")
        self.assertIn("already requested in #1", out[2].body)

    def test_partial_duplicate_stays_open(self):
        prs = {A: pr(100), B: pr(7, repo=B.repo)}
        first = req(1, str(A), created="2026-12-01T00:00:00Z")
        second = req(2, f"{A}\n{B}", created="2026-12-05T00:00:00Z")
        d = run([first, second], prs)[2]
        self.assertIsNone(d.close_reason)
        self.assertEqual(d.accepted, [B])
        self.assertIn(marker("dup", str(A)), d.body)

    def test_invalid_closes(self):
        prs = {PRRef("vllm-project/vllm", 5): pr(5, state="MERGED", merged=True)}
        d = run([req(1, "someone/else#3\nvllm-project/vllm#5\nplease review")], prs)[1]
        self.assertEqual(d.close_reason, "not_planned")
        self.assertIn("invalid", d.labels)
        self.assertIn("not in an allowed repository", d.body)
        self.assertIn("already merged", d.body)
        self.assertIn("not a pull request link", d.body)

    def test_reviewer_own_pr_rejected(self):
        d = run([req(1, str(A))], {A: pr(100, author=REVIEWER)})[1]
        self.assertEqual(d.close_reason, "not_planned")

    def test_missing_pr_rejected(self):
        d = run([req(1, str(A))], {A: None})[1]
        self.assertIn("not found", d.body)

    def test_review_notification_once(self):
        reviewed = pr(100, reviews=[("CHANGES_REQUESTED", "2026-12-21T00:00:00Z", 555)])
        acked = bot_comment(marker("ack", str(A)))
        d = run([req(1, str(A), [acked])], {A: reviewed})[1]
        self.assertIn("changes requested", d.body)
        self.assertIn(marker("reviewed", f"{A}:555"), d.body)
        notified = bot_comment(marker("reviewed", f"{A}:555"))
        d = run([req(1, str(A), [acked, notified])], {A: reviewed})[1]
        self.assertIsNone(d.body)

    def test_review_before_request_not_notified(self):
        old = pr(100, reviews=[("COMMENTED", "2026-12-10T00:00:00Z")])
        acked = bot_comment(marker("ack", str(A)))
        self.assertIsNone(run([req(1, str(A), [acked])], {A: old})[1].body)

    def test_finished_closes_completed(self):
        acked = bot_comment(marker("ack", str(A)))
        d = run([req(1, str(A), [acked])], {A: pr(100, state="MERGED", merged=True)})[1]
        self.assertEqual(d.close_reason, "completed")
        self.assertIn("merged or closed", d.body)


if __name__ == "__main__":
    unittest.main()
