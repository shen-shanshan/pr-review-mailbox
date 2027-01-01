import tempfile
import unittest
from pathlib import Path

from helpers import pr
from mailbox.archive import Archive, archivable, load, roll, save, slim
from mailbox.refs import PRRef

REPO = "vllm-project/vllm"
REVIEWED = [("COMMENTED", "2026-11-01T00:00:00Z")]


def merged(number, closed, reviews=REVIEWED, **kw):
    return pr(number, state="MERGED", merged=True, closed=closed, reviews=reviews,
              commits=["2026-10-01T00:00:00Z"], files=["vllm/x.py"], **kw)


class ArchiveTest(unittest.TestCase):
    def test_archivable(self):
        self.assertTrue(archivable(merged(1, "2026-12-01T00:00:00Z")))
        self.assertFalse(archivable(merged(1, "2026-12-01T00:00:00Z", reviews=[])))
        self.assertFalse(archivable(merged(1, "2026-12-01T00:00:00Z",
                                           reviews=[("PENDING", "2026-11-01T00:00:00Z")])))
        self.assertFalse(archivable(pr(1, reviews=REVIEWED)))  # open
        self.assertFalse(archivable(None))

    def test_slim_keeps_tagging_fields_only(self):
        s = slim(merged(1, "2026-12-01T00:00:00Z", labels=["rocm"]))
        self.assertNotIn("commits", s)
        self.assertNotIn("latestReviews", s)
        self.assertEqual(s["files"], {"nodes": [{"path": "vllm/x.py"}]})
        self.assertEqual(s["labels"], {"nodes": [{"name": "rocm"}]})

    def test_roll(self):
        old = Archive("2026-12-01", {PRRef(REPO, 1): slim(merged(1, "2026-11-20T00:00:00Z"))})
        fetched = {
            PRRef(REPO, 2): merged(2, "2026-12-15T00:00:00Z"),     # before new cutoff
            PRRef(REPO, 3): merged(3, "2027-01-01T05:00:00Z"),     # on the cutoff day
            PRRef(REPO, 4): merged(4, "2026-12-15T00:00:00Z", reviews=[]),
            PRRef(REPO, 5): pr(5, reviews=REVIEWED),               # open
            PRRef(REPO, 6): None,
        }
        new = roll(old, fetched, "2027-01-01")
        self.assertEqual(new.cutoff, "2027-01-01")
        self.assertEqual(sorted(r.number for r in new.prs), [1, 2])
        self.assertEqual(old.cutoff, "2026-12-01")  # input untouched

    def test_save_load_roundtrip(self):
        a = Archive("2027-01-01", {PRRef(REPO, n): slim(merged(n, "2026-12-01T00:00:00Z"))
                                   for n in (3, 1, 2)})
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "a.json"
            save(a, path)
            b = load(path)
            self.assertEqual(b.cutoff, "2027-01-01")
            self.assertEqual(b.prs, a.prs)
            self.assertLess(path.read_text().index('"number": 1'), path.read_text().index('"number": 3'))

    def test_missing_file(self):
        self.assertEqual(load(Path("/nonexistent/archive.json")), Archive())


if __name__ == "__main__":
    unittest.main()
