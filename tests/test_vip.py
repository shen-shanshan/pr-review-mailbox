import unittest

from helpers import REVIEWER, SETTINGS, form_body, issue, pr
from mailbox.build import Tracked, build_data, compute_statuses
from mailbox.config import load_categories
from mailbox.intake import RequestIssue, decide, marker, owned_refs
from mailbox.refs import PRRef
from mailbox.status import compute_status

VIP = "whx-sjtu"  # listed in config/settings.yaml
A = PRRef("vllm-project/vllm", 100)
B = PRRef("vllm-project/vllm", 200)


def req(number, ref, user, created):
    raw = issue(number, form_body(str(ref)), user=user, created=created)
    return RequestIssue.from_api(raw, [], SETTINGS)


class VipTest(unittest.TestCase):
    def test_config(self):
        self.assertTrue(SETTINGS.is_vip("WHX-SJTU"))
        self.assertTrue(SETTINGS.is_vip("Fangzhou-Ai"))
        self.assertFalse(SETTINGS.is_vip("bob"))

    def test_vip_reply_mentions_front_of_queue(self):
        prs = {A: pr(100)}
        vip = req(1, A, VIP, "2026-12-20T00:00:00Z")
        owner = owned_refs([vip], prs, SETTINGS)
        d = decide(vip, owner, prs, {A: "queued"}, {A: 1}, 1, SETTINGS)
        self.assertIn("you are a VIP of this project", d.body)
        self.assertIn(f"@{VIP}", d.body)
        plain = req(2, A, "bob", "2026-12-20T00:00:00Z")
        d = decide(plain, owned_refs([plain], prs, SETTINGS), prs, {A: "queued"}, {A: 1}, 1, SETTINGS)
        self.assertNotIn("VIP", d.body)

    def test_vip_takes_over_a_pr_requested_earlier(self):
        prs = {A: pr(100)}
        first = req(1, A, "bob", "2026-12-01T00:00:00Z")
        first.markers.add(("ack", str(A)))
        later_vip = req(2, A, VIP, "2026-12-10T00:00:00Z")
        owner = owned_refs([first, later_vip], prs, SETTINGS)
        self.assertEqual(owner[A], 2)
        d = decide(first, owner, prs, {A: "queued"}, {A: 1}, 1, SETTINGS)
        self.assertEqual(d.close_reason, "duplicate")
        self.assertIn("already requested in #2", d.body)

    def test_queue_puts_vip_first(self):
        early = Tracked(A, pr(100), {"request"}, [req(1, A, "bob", "2026-12-01T00:00:00Z")])
        late_vip = Tracked(B, pr(200), {"request"}, [req(2, B, VIP, "2026-12-20T00:00:00Z")])
        tracked = [early, late_vip]
        data = build_data(tracked, compute_statuses(tracked, REVIEWER), load_categories(),
                          SETTINGS, "now")
        by = {p["number"]: p for p in data["prs"]}
        self.assertEqual(by[200]["queue_position"], 1)
        self.assertEqual(by[100]["queue_position"], 2)
        self.assertTrue(by[200]["vip"])
        self.assertTrue(by[200]["requests"][0]["vip"])
        self.assertFalse(by[100]["vip"])

    def test_vip_author_alone_is_not_vip(self):
        t = Tracked(A, pr(100, author=VIP), {"request"}, [req(1, A, "bob", "2026-12-01T00:00:00Z")])
        data = build_data([t], {A: compute_status(t.pr, REVIEWER)}, [], SETTINGS, "now")
        self.assertFalse(data["prs"][0]["vip"])


if __name__ == "__main__":
    unittest.main()
