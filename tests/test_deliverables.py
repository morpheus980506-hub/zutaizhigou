"""Standard engineering-package integrity and safe round-trip tests."""
import base64
import hashlib
import io
import json
import sys
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import deliverables, engine


def sample():
    return json.loads((ROOT / "data/samples/pump_station.json").read_text(encoding="utf-8"))


class DeliverableTests(unittest.TestCase):
    def setUp(self):
        self.project = engine.generate(sample(), mode="offline")
        self.project["overrides"] = {"pages": [{"id": "overview", "name": "人工复核总览"}], "bindings": [], "points": []}
        self.encoded = base64.b64encode(deliverables.export_package(self.project, "1.4.0")).decode("ascii")

    def test_package_contains_delivery_tables_and_valid_hashes(self):
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(self.encoded))) as archive:
            names = set(archive.namelist())
            expected = {"devices", "connections", "points", "alarms", "pages", "widgets", "bindings"}
            self.assertTrue({"tables/" + name + ".csv" for name in expected} <= names)
            self.assertIn("input.json", names)
            self.assertIn("project.json", names)
            self.assertIn("review-summary.json", names)
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["packageType"], deliverables.PACKAGE_TYPE)
            self.assertEqual(manifest["counts"]["devices"], len(self.project["devices"]))
            self.assertGreater(manifest["counts"]["bindings"], 0)
            for name, digest in manifest["files"].items():
                self.assertEqual(hashlib.sha256(archive.read(name)).hexdigest(), digest)
            self.assertTrue(archive.read("tables/points.csv").startswith(b"\xef\xbb\xbf"))

    def test_verified_round_trip_restores_input_and_overrides_only(self):
        result = deliverables.import_package(self.encoded)
        self.assertEqual(result["input"], self.project["rawInputs"])
        self.assertEqual(result["overrides"], self.project["overrides"])
        self.assertFalse(result["source"]["reviewInherited"])
        self.assertEqual(result["source"]["verifiedFiles"], 12)
        self.assertNotIn("review", result)
        self.assertNotIn("publication", result)

    def test_tampered_delivery_table_is_rejected(self):
        raw = base64.b64decode(self.encoded)
        source = zipfile.ZipFile(io.BytesIO(raw))
        output = io.BytesIO()
        with source, zipfile.ZipFile(output, "w") as target:
            for info in source.infolist():
                data = source.read(info.filename)
                if info.filename == "tables/devices.csv":
                    data += b"GHOST,changed,pump\r\n"
                target.writestr(info, data)
        encoded = base64.b64encode(output.getvalue()).decode("ascii")
        with self.assertRaisesRegex(ValueError, "tables/devices.csv"):
            deliverables.import_package(encoded)

    def test_invalid_archive_and_unsafe_path_are_rejected(self):
        with self.assertRaises(ValueError):
            deliverables.import_package("not-base64")
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            archive.writestr("../escape.json", "{}")
        with self.assertRaisesRegex(ValueError, "路径"):
            deliverables.import_package(base64.b64encode(output.getvalue()).decode("ascii"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
