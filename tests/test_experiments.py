"""Experiment-record validation and aggregation tests; all data is synthetic."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import experiments


def comparison(success=True):
    row = {
        "generationCompleted": True,
        "firstGenerationSuccess": success,
        "totalMs": 12.5,
        "structureErrors": 0 if success else 1,
        "structureWarnings": 0,
        "telemetry": {"usage": {"total_tokens": 100}, "requestAttempts": 1, "retryCount": 0, "success": True},
        "estimatedCost": 0.002,
    }
    return {
        "experiment": {"runsPerGroup": 1, "sameInput": True},
        "baseline": dict(row, telemetry={}),
        "enhanced": copy.deepcopy(row),
        "pureModel": copy.deepcopy(row),
        "note": "synthetic unit-test fixture",
    }


class ExperimentRecordTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="experiment-records-")
        self.path = Path(self.tmp.name) / "records.json"
        self.project = {"id": "pjt_aaaaaaaaaa", "title": "测试工程", "revision": 3}
        self.interface = {"configured": True, "mode": "openai_compatible", "label": "Mock", "model": "test-model",
                          "provider": "127.0.0.1:9999", "key": "must-not-be-persisted"}

    def tearDown(self):
        self.tmp.cleanup()

    def create(self, success=True):
        return experiments.create(self.project, comparison(success), self.interface, "1.3.0", self.path)

    def manual(self):
        groups = {}
        for key in experiments.GROUPS:
            groups[key] = {
                "correctBindings": 8, "totalBindings": 10,
                "detectedFaults": 3, "injectedFaults": 4,
                "manualCorrections": 2, "reviewMinutes": 6.5,
            }
        return {
            "tester": "测试员", "testDate": "2026-12-30",
            "environment": "本地 Mock 自动化测试，不是真实模型实验",
            "codeVersion": "test-hash", "blindTest": False,
            "manualBaselineMinutes": 30, "notes": "仅验证记录结构", "groups": groups,
        }

    def test_new_record_has_only_automatic_results_and_null_manual_metrics(self):
        record = self.create()
        self.assertEqual(record["status"], "pending_confirmation")
        self.assertFalse(record["confirmation"]["confirmed"])
        self.assertIn("不自动等同", record["evidenceScope"])
        for group in experiments.GROUPS:
            self.assertTrue(all(value is None for value in record["manual"]["groups"][group].values()))
        listing = experiments.listing(self.path)
        self.assertEqual(listing["summary"]["totalRecords"], 1)
        self.assertEqual(listing["summary"]["confirmedRecords"], 0)
        self.assertIsNone(listing["summary"]["groups"]["enhanced"]["firstPassRate"])

    def test_condition_snapshot_is_automatic_read_only_and_excludes_secrets(self):
        record = self.create()
        snapshot = record["conditionSnapshot"]
        self.assertEqual(snapshot["softwareVersion"], "1.3.0")
        self.assertEqual(snapshot["model"]["provider"], "127.0.0.1:9999")
        self.assertEqual(snapshot["groups"]["baseline"]["requestAttempts"], 0)
        self.assertEqual(snapshot["groups"]["enhanced"]["requestAttempts"], 1)
        self.assertEqual(snapshot["groups"]["enhanced"]["mockAttribution"], "pending_human_confirmation")
        self.assertEqual(snapshot["promptTemplates"]["semantic"]["version"], "semantic-v1")
        self.assertEqual(snapshot["promptTemplates"]["pureModel"]["version"], "pure-v1")
        self.assertNotIn("must-not-be-persisted", json.dumps(record, ensure_ascii=False))
        before = copy.deepcopy(snapshot)
        experiments.update(record["id"], {"manual": self.manual(), "conditionSnapshot": {"model": "tampered"},
                                          "interface": {"model": "tampered"}}, self.path)
        stored = json.loads(self.path.read_text(encoding="utf-8"))[0]
        self.assertEqual(stored["conditionSnapshot"], before)
        self.assertEqual(stored["interface"]["model"], "test-model")

    def test_snapshot_columns_are_exported(self):
        self.create()
        text = experiments.export_csv(self.path).decode("utf-8-sig")
        for value in ("输入指纹", "实际执行模式", "提示词版本", "semantic-v1", "provider_default", "pending_human_confirmation"):
            self.assertIn(value, text)
        self.assertNotIn("must-not-be-persisted", text)

    def test_invalid_human_numbers_are_rejected(self):
        record = self.create()
        for mutate in (
            lambda m: m["groups"]["enhanced"].update(correctBindings=-1),
            lambda m: m["groups"]["enhanced"].update(correctBindings=11),
            lambda m: m["groups"]["enhanced"].update(detectedFaults=5),
            lambda m: m.update(manualBaselineMinutes=float("nan")),
            lambda m: m.update(blindTest=True, codeVersion=""),
        ):
            payload = self.manual()
            mutate(payload)
            with self.assertRaises(ValueError):
                experiments.update(record["id"], {"manual": payload}, self.path)

    def test_confirmation_requires_real_world_attribution_fields(self):
        record = self.create()
        payload = self.manual()
        payload["environment"] = ""
        with self.assertRaisesRegex(ValueError, "实验环境"):
            experiments.update(record["id"], {"manual": payload, "confirm": True, "acknowledged": True}, self.path)
        with self.assertRaisesRegex(ValueError, "真实性声明"):
            experiments.update(record["id"], {"manual": self.manual(), "confirm": True, "acknowledged": False}, self.path)

    def test_confirmed_record_aggregates_only_complete_manual_metrics(self):
        record = self.create()
        updated = experiments.update(record["id"], {"manual": self.manual(), "confirm": True, "acknowledged": True}, self.path)
        self.assertEqual(updated["status"], "confirmed")
        self.create(success=False)  # Pending record must not affect aggregates.
        result = experiments.listing(self.path)
        enhanced = result["summary"]["groups"]["enhanced"]
        self.assertEqual(result["summary"]["totalRecords"], 2)
        self.assertEqual(result["summary"]["confirmedRecords"], 1)
        self.assertEqual(enhanced["runs"], 1)
        self.assertEqual(enhanced["firstPassRate"], 100)
        self.assertEqual(enhanced["manualBindingAccuracy"], 80)
        self.assertEqual(enhanced["faultDetectionRate"], 75)
        self.assertEqual(enhanced["manualCorrections"], 2)
        self.assertEqual(enhanced["averageReviewMinutes"], 6.5)

    def test_json_persistence_and_csv_export_preserve_pending_values(self):
        record = self.create()
        experiments.update(record["id"], {"manual": self.manual(), "confirm": True, "acknowledged": True}, self.path)
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(raw[0]["comparison"]["enhanced"]["totalMs"], 12.5)
        text = experiments.export_csv(self.path).decode("utf-8-sig")
        self.assertIn("人工绑定准确率%", text)
        self.assertIn("80.0", text)
        self.assertIn("本地 Mock 自动化测试", text)
        self.assertNotIn("apiKey", text)


if __name__ == "__main__":
    unittest.main()
