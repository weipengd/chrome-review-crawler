import json
import tempfile
import unittest
from pathlib import Path
from main import normalize, merge_save, make_args, EXTENSION_ID

class ReviewTests(unittest.TestCase):
    def test_preserve_original(self):
        text = "Original review. 原文\nSecond line."
        r = normalize({"reviews":[{"id":"x", "rating":1, "comment":text, "createTime":"2026-12-01T00:00:00Z"}]}, EXTENSION_ID)
        self.assertEqual(r[0]["content"], text)
        self.assertEqual(r[0]["rating"], 1)
    def test_reject_missing_fields(self):
        with self.assertRaises(ValueError):
            normalize([{"rating":1,"text":"synthetic"}], EXTENSION_ID)
    def test_schema(self):
        self.assertEqual(make_args({"properties":{"id":{},"limit":{"maximum":50}},"required":["id"]},EXTENSION_ID),{"id":EXTENSION_ID,"limit":50})
        with self.assertRaises(ValueError):
            make_args({"properties":{"id":{}}, "required":["id","unknown"]},EXTENSION_ID)
    def test_incremental_and_empty_preserves(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"reviews_result.json"
            rows=normalize([{"id":"x","rating":1,"text":"fixture","date":"2026-12-01"}], EXTENSION_ID)
            self.assertEqual(merge_save(p, EXTENSION_ID, rows),(1,1))
            self.assertEqual(merge_save(p, EXTENSION_ID, rows),(1,1))
            before=p.read_bytes()
            with self.assertRaises(ValueError):
                merge_save(p, EXTENSION_ID, [])
            self.assertEqual(p.read_bytes(),before)
    def test_invalid_target(self):
        with self.assertRaises(ValueError):
            make_args({"properties":{"id":{}}},"bad")
if __name__=="__main__":
    unittest.main()
