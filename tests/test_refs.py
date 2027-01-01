import unittest

import helpers  # noqa: F401
from mailbox.refs import PRRef, find_refs, parse_request_body, unparsed_lines


class FindRefsTest(unittest.TestCase):
    def test_urls_and_short_refs(self):
        text = """
        https://github.com/vllm-project/vllm/pull/12345
        Inferact/amd-kernels#67
        see https://github.com/vllm-project/vllm/pull/12345/files too
        """
        self.assertEqual(find_refs(text), [
            PRRef("vllm-project/vllm", 12345), PRRef("Inferact/amd-kernels", 67)])

    def test_dedup_is_case_insensitive(self):
        self.assertEqual(len(find_refs("vllm-project/vllm#1 VLLM-project/VLLM#1")), 1)

    def test_ignores_issue_urls_and_bare_numbers(self):
        self.assertEqual(find_refs("https://github.com/a/b/issues/3 #12 PR 45"), [])

    def test_ref_not_inside_path(self):
        self.assertEqual(find_refs("https://example.com/x/a/b#3"), [])

    def test_parse_single(self):
        self.assertEqual(PRRef.parse("vllm-project/vllm#9"), PRRef("vllm-project/vllm", 9))
        with self.assertRaises(ValueError):
            PRRef.parse("nothing")


class BodyTest(unittest.TestCase):
    def test_form_sections(self):
        body = ("### Pull requests\n\nvllm-project/vllm#1\nhello\n\n"
                "### Notes\n\nplease look")
        prs, notes = parse_request_body(body)
        self.assertEqual(find_refs(prs), [PRRef("vllm-project/vllm", 1)])
        self.assertEqual(notes, "please look")
        self.assertEqual(unparsed_lines(prs), ["hello"])

    def test_no_response(self):
        _, notes = parse_request_body("### Pull requests\n\na/b#1\n\n### Notes\n\n_No response_")
        self.assertEqual(notes, "")

    def test_free_form_body(self):
        prs, notes = parse_request_body("Please review vllm-project/vllm#5")
        self.assertEqual(find_refs(prs), [PRRef("vllm-project/vllm", 5)])
        self.assertEqual(notes, "")


if __name__ == "__main__":
    unittest.main()
