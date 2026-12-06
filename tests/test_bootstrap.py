import importlib.util
from pathlib import Path
import tempfile
import unittest

PATH = Path(__file__).resolve().parents[1] / "deploy/init.py"
spec = importlib.util.spec_from_file_location("bootstrap", PATH)
bootstrap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bootstrap)


class BootstrapTest(unittest.TestCase):
    def test_changed_data_or_target_changes_fingerprint(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "movie_stats.jsonl"
            path.write_text('{"movie_id":"m1"}\n')
            first = bootstrap.snapshot_fingerprint(directory, "index", "collection")
            self.assertEqual(
                first, bootstrap.snapshot_fingerprint(directory, "index", "collection")
            )
            self.assertNotEqual(
                first, bootstrap.snapshot_fingerprint(directory, "other", "collection")
            )
            self.assertNotEqual(
                first, bootstrap.snapshot_fingerprint(directory, "index", "other")
            )
            path.write_text('{"movie_id":"m2"}\n')
            self.assertNotEqual(
                first, bootstrap.snapshot_fingerprint(directory, "index", "collection")
            )

    def test_mac_metadata_does_not_change_fingerprint(self):
        with tempfile.TemporaryDirectory() as directory:
            first = bootstrap.snapshot_fingerprint(directory, "index", "collection")
            (Path(directory) / "._movie_stats.jsonl").write_bytes(b"metadata")
            self.assertEqual(
                first, bootstrap.snapshot_fingerprint(directory, "index", "collection")
            )
