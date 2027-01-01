import json
import tempfile
import unittest
from pathlib import Path

from steam_python_tools.cloud_storage import (
    atomic_write_json,
    backup_file,
    clean_entries,
    load_entries,
    merge_collections,
)


class CloudStorageTests(unittest.TestCase):
    def test_clean_entries(self):
        data = [
            ["NewContentRollup_1", {"value": "1"}],
            ["user-collections.uc-1", {"value": '{"name":"RPG","added":[1]}', "is_deleted": True}],
            ["user-collections.favorite", {"value": '{"added":[2]}', "version": "3", "conflictResolutionMethod": "x"}],
        ]
        cleaned, stats = clean_entries(data)
        self.assertEqual(stats["removed_rollup"], 1)
        self.assertEqual(stats["removed_deleted"], 1)
        self.assertEqual(stats["removed_fields"], 1)
        self.assertEqual(len(cleaned), 1)
        self.assertEqual(cleaned[0][1]["version"], "3")
        self.assertNotIn("conflictResolutionMethod", cleaned[0][1])

    def test_merge_preserves_non_collections_and_tombstones_missing(self):
        target = [
            ["whatsnew_lastseen", {"value": "10", "version": "5", "timestamp": 100}],
            ["user-collections.uc-keep", {"value": json.dumps({"name": "Old", "added": [1]}), "version": "1"}],
            ["user-collections.uc-extra", {"value": json.dumps({"name": "Extra", "added": [9]}), "version": "2"}],
        ]
        source = [
            ["user-collections.uc-keep", {"value": json.dumps({"name": "New", "added": [1, 2]})}],
            ["user-collections.uc-new", {"value": json.dumps({"name": "Added", "added": []})}],
            ["other-key", {"value": "ignored"}],
        ]
        merged, stats = merge_collections(target, source)
        m = dict(merged)
        self.assertEqual(stats, {"added": 1, "updated": 1, "deleted": 1, "unchanged": 0})
        self.assertEqual(m["whatsnew_lastseen"], target[0][1])
        self.assertNotIn("other-key", m)
        self.assertTrue(m["user-collections.uc-extra"]["is_deleted"])
        self.assertEqual(json.loads(m["user-collections.uc-keep"]["value"])["name"], "New")

    def test_atomic_write_backup_and_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cloud-storage-namespace-1.json"
            atomic_write_json(path, [["a", {"value": "1"}]])
            b1 = backup_file(path)
            b2 = backup_file(path)
            self.assertNotEqual(b1, b2)
            self.assertTrue(b1.exists() and b2.exists())
            self.assertEqual(load_entries(path), [["a", {"value": "1"}]])


if __name__ == "__main__":
    unittest.main()
