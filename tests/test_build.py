import unittest

from helpers import REVIEWER, SETTINGS, form_body, issue, pr
from mailbox.build import Tracked, build_data, compute_statuses, request_time
from mailbox.config import Override, load_categories
from mailbox.intake import RequestIssue
from mailbox.refs import PRRef

DIMS = load_categories()


def request(number, created, notes=""):
    raw = issue(number, form_body("vllm-project/vllm#1", notes), created=created)
    return RequestIssue.from_api(raw, [], SETTINGS)


class BuildTest(unittest.TestCase):
    def test_queue_order_by_request_time(self):
        a, b = PRRef("vllm-project/vllm", 1), PRRef("vllm-project/vllm", 2)
        tracked = [
            Tracked(a, pr(1), {"request"}, [request(5, "2026-12-10T00:00:00Z")]),
            Tracked(b, pr(2), {"request"}, [request(3, "2026-12-01T00:00:00Z")]),
        ]
        data = build_data(tracked, compute_statuses(tracked, REVIEWER), DIMS, SETTINGS,
                          "2027-01-01T00:00:00Z")
        pos = {p["number"]: p["queue_position"] for p in data["prs"]}
        self.assertEqual(pos, {2: 1, 1: 2})

    def test_request_time_sources(self):
        ref = PRRef("vllm-project/vllm", 1)
        reviewed = Tracked(ref, pr(1, reviews=[("COMMENTED", "2026-12-05T00:00:00Z")]))
        self.assertEqual(request_time(reviewed), "2026-12-05T00:00:00Z")
        manual = Tracked(ref, pr(1), override=Override(ref, add=True, added_at="2026-11-01T00:00:00Z"))
        self.assertEqual(request_time(manual), "2026-11-01T00:00:00Z")
        manual_no_date = Tracked(ref, pr(1, created="2026-10-01T00:00:00Z"),
                                 override=Override(ref, add=True))
        self.assertEqual(request_time(manual_no_date), "2026-10-01T00:00:00Z")

    def test_tags_notes_and_override_groups(self):
        ref = PRRef("vllm-project/vllm", 1)
        t = Tracked(ref, pr(1, title="[ROCm][Perf] x"), {"request"},
                    [request(2, "2026-12-01T00:00:00Z", "n" * 300)],
                    Override(ref, note="hi", groups={"feature": ["attention"]}))
        p = build_data([t], compute_statuses([t], REVIEWER), DIMS, SETTINGS, "now")["prs"][0]
        self.assertEqual(p["tags"]["status"], ["queued"])
        self.assertEqual(p["tags"]["repo"], ["vllm"])
        self.assertEqual(p["tags"]["feature"], ["attention"])
        self.assertEqual(p["tags"]["type"], ["perf"])
        self.assertEqual(p["note"], "hi")
        self.assertEqual(len(p["requests"][0]["notes"]), 200)

    def test_dimensions_include_status_repo_other(self):
        data = build_data([], {}, DIMS, SETTINGS, "now")
        ids = [d["id"] for d in data["dimensions"]]
        self.assertEqual(ids[:2], ["status", "repo"])
        self.assertEqual(data["dimensions"][2]["groups"][-1]["id"], "other")


if __name__ == "__main__":
    unittest.main()
