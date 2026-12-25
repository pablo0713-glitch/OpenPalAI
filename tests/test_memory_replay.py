from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts.replay_memory import ROOT, failures, grade, worker


class ReplayTests(TestCase):
    def test_offline_recall(self):
        with TemporaryDirectory() as folder:
            for vectors in (True, False):
                with self.subTest(vectors=vectors):
                    rows = worker(ROOT, Path(folder) / str(vectors), vectors)
                    self.assertEqual(failures(rows, vectors), [])
                    self.assertEqual(sum(r["top5"] is True for r in rows), 6 if vectors else 5)
                    self.assertTrue(any(r["probes"] for r in rows))
                    self.assertTrue(all(r["chars"] >= r["peak"] > 0 for r in rows))

    def test_grader_detects_early_leaks_and_missing_correction(self):
        result = grade("current", "src05", ["src10", "src04"])
        self.assertTrue(result["disclosure"])
        self.assertTrue(result["stale"])
        self.assertFalse(result["top5"])
        self.assertTrue(grade("unrelated", None, ["src02"])["false_recall"])
        self.assertFalse(grade("exact", "src01", ["src02 src03 src04 src05 src06 src01"])["top5"])
