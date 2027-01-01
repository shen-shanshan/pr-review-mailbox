import unittest

import helpers  # noqa: F401
from mailbox.refs import PRRef
from sync import FIRST_YEAR, search_merged


class FakeGitHub:
    def __init__(self, total):
        self.total, self.queries = total, []

    def search_count(self, query):
        return self.total

    def search_prs(self, query):
        self.queries.append(query)
        return [PRRef("vllm-project/vllm", len(self.queries))]


class SearchMergedTest(unittest.TestCase):
    def test_single_query_up_to_1000(self):
        gh = FakeGitHub(1000)
        self.assertEqual(len(search_merged(gh, "q is:merged", 2027)), 1)
        self.assertEqual(gh.queries, ["q is:merged"])

    def test_split_by_year_above_1000(self):
        gh = FakeGitHub(1001)
        refs = search_merged(gh, "q is:merged", 2027)
        self.assertEqual(len(refs), 2027 - FIRST_YEAR + 1)
        self.assertEqual(gh.queries[0], f"q is:merged merged:{FIRST_YEAR}-01-01..{FIRST_YEAR}-12-31")
        self.assertEqual(gh.queries[-1], "q is:merged merged:2027-01-01..2027-12-31")


if __name__ == "__main__":
    unittest.main()
