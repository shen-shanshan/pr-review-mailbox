import unittest

from helpers import REVIEWER, pr
from mailbox.status import (APPROVED, CLOSED, MERGED, NEEDS_REREVIEW, QUEUED, WAITING_ON_AUTHOR,
                            compute_status)

T1, T2, T3 = "2026-12-01T00:00:00Z", "2026-12-02T00:00:00Z", "2026-12-03T00:00:00Z"


class StatusTest(unittest.TestCase):
    def status(self, **kw):
        return compute_status(pr(**kw), REVIEWER)

    def test_queued_without_review(self):
        self.assertEqual(self.status(commits=[T1]), QUEUED)

    def test_pending_review_does_not_count(self):
        self.assertEqual(self.status(reviews=[("PENDING", T2)]), QUEUED)

    def test_waiting_on_author(self):
        self.assertEqual(self.status(reviews=[("CHANGES_REQUESTED", T2)], commits=[T1]),
                         WAITING_ON_AUTHOR)
        self.assertEqual(self.status(reviews=[("COMMENTED", T2)], commits=[T1]),
                         WAITING_ON_AUTHOR)

    def test_push_after_review(self):
        self.assertEqual(self.status(reviews=[("COMMENTED", T2)], commits=[T1, T3]),
                         NEEDS_REREVIEW)

    def test_force_push_after_review(self):
        self.assertEqual(self.status(reviews=[("COMMENTED", T2)], commits=[T1],
                                     force_pushes=[T3]), NEEDS_REREVIEW)

    def test_merge_commit_is_not_a_push(self):
        self.assertEqual(self.status(reviews=[("COMMENTED", T2)], commits=[T1, (T3, 2)]),
                         WAITING_ON_AUTHOR)

    def test_rerequest_after_review(self):
        self.assertEqual(self.status(reviews=[("COMMENTED", T2)], commits=[T1],
                                     rerequests=[(REVIEWER, T3)]), NEEDS_REREVIEW)
        self.assertEqual(self.status(reviews=[("COMMENTED", T2)], commits=[T1],
                                     rerequests=[("someone-else", T3)]), WAITING_ON_AUTHOR)

    def test_approved(self):
        self.assertEqual(self.status(reviews=[("APPROVED", T2)], commits=[T1]), APPROVED)

    def test_comment_after_approval_keeps_approved(self):
        self.assertEqual(self.status(reviews=[("APPROVED", T2), ("COMMENTED", T3)],
                                     commits=[T1]), APPROVED)

    def test_changes_requested_after_approval(self):
        self.assertEqual(self.status(reviews=[("APPROVED", T1), ("CHANGES_REQUESTED", T2)],
                                     commits=[T1]), WAITING_ON_AUTHOR)

    def test_push_after_approval_stays_approved(self):
        self.assertEqual(self.status(reviews=[("APPROVED", T2)], commits=[T3]), APPROVED)
        self.assertEqual(self.status(reviews=[("APPROVED", T2)], commits=[T1],
                                     force_pushes=[T3]), APPROVED)

    def test_rerequest_after_approval(self):
        self.assertEqual(self.status(reviews=[("APPROVED", T2)], commits=[T3],
                                     rerequests=[(REVIEWER, T3)]), NEEDS_REREVIEW)

    def test_merged_and_closed(self):
        self.assertEqual(self.status(state="MERGED", merged=True), MERGED)
        self.assertEqual(self.status(state="CLOSED"), CLOSED)


if __name__ == "__main__":
    unittest.main()
