"""Independent failure injection and complete HTTP revision lifecycle tests.

Run: python -m unittest discover -s tests -p test_engineering.py -v
All persistence is redirected to a temporary directory. No real model is called.
"""
import copy
import io
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import assurance, engine, workflow
import server


def sample():
    return json.loads((ROOT / "data/samples/pump_station.json").read_text(encoding="utf-8"))


class InputTests(unittest.TestCase):
    def reject(self, mutate, code):
        p = sample()
        mutate(p)
        check = assurance.preflight(p)
        self.assertFalse(check["ok"])
        self.assertIn(code, {i["code"] for i in check["issues"]})
        with self.assertRaises(engine.InputError):
            engine.generate(p, mode="offline")

    def test_valid_samples(self):
        for f in (ROOT / "data/samples").glob("*.json"):
            self.assertTrue(assurance.preflight(json.loads(f.read_text(encoding="utf-8")))["ok"])

    def test_duplicate_devices(self):
        self.reject(lambda p: p["devices"].append(copy.deepcopy(p["devices"][0])), "duplicate_device")

    def test_duplicate_points(self):
        self.reject(lambda p: p["points"].append(copy.deepcopy(p["points"][0])), "duplicate_point")

    def test_missing_point_owner(self):
        self.reject(lambda p: p["points"][0].update(deviceId="GHOST"), "point_device")

    def test_invalid_connection(self):
        self.reject(lambda p: p["connections"][0].update(to="GHOST"), "connection_device")

    def test_alias_duplicate_connection(self):
        self.reject(lambda p: p["connections"].append(dict(p["connections"][0], kind="electrical")), "duplicate_connection")

    def test_non_object_row(self):
        self.reject(lambda p: p["points"].append(None), "row_object")

    def test_inverted_range(self):
        self.reject(lambda p: p["points"][0].update(min=12, max=10), "range_order")

    def test_inverted_alarms(self):
        self.reject(lambda p: p["points"][0].update(alarmLow=10.8, alarmHigh=9.2), "alarm_order")

    def test_non_finite_numbers(self):
        for v in (float("nan"), float("inf"), "NaN", "Infinity", "oops"):
            self.reject(lambda p: p["points"][0].update(init=v), "finite_number")

    def test_out_of_range(self):
        self.reject(lambda p: p["points"][0].update(init=1000), "outside_range")

    def test_explicit_readonly(self):
        p = sample()
        next(x for x in p["points"] if x["tag"] == "RUN")["writable"] = False
        out = engine.generate(p, mode="offline")
        self.assertFalse(next(x for x in out["points"] if x["tag"] == "RUN")["writable"])

    def test_csv_chinese_headers_and_quotes(self):
        rows = assurance.import_csv("devices", '\ufeff设备编号,设备名称,设备类型\r\nM01,"测试,设备",电表\r\n')
        self.assertEqual(rows, [{"id": "M01", "name": "测试,设备", "type": "电表"}])

    def test_csv_rejects_bad_rows(self):
        for text in ("id,name,type\nA,x,pump,extra", "id,name,id\nA,x,A", "unknown\nx"):
            with self.assertRaises(ValueError):
                assurance.import_csv("devices", text)
        with self.assertRaises(ValueError):
            assurance.import_csv("points", "deviceId,tag,name,kind,init\nA,P,功率,测量,NaN")


class IndependentAuditTests(unittest.TestCase):
    def setUp(self):
        self.p = engine.generate(sample(), mode="offline")
        self.scene = next(p for p in self.p["pages"] if p["kind"] == "scene")

    def assertCode(self, code):
        check = assurance.audit(self.p)
        self.assertFalse(check["ok"])
        self.assertIn(code, {i["code"] for i in check["issues"]})

    def test_baseline(self):
        self.assertTrue(assurance.audit(self.p)["ok"])
        self.assertEqual(assurance.audit(self.p)["metrics"]["accessiblePoints"], len(self.p["points"]))

    def test_overlap_injection(self):
        a, b = self.scene["widgets"][:2]
        b.update(x=a["x"], y=a["y"])
        self.assertCode("layout_overlap")

    def test_bounds_injection(self):
        self.scene["widgets"][0]["x"] = -1
        self.assertCode("layout_bounds")

    def test_dangling_reference_injection(self):
        self.scene["widgets"][0]["primaryPointId"] = "GHOST.X"
        self.assertCode("dangling_binding")

    def test_missing_edge_injection(self):
        self.scene["edges"].pop()
        self.assertCode("unmapped_connection")

    def test_alarm_consistency_injection(self):
        self.p["alarms"][0]["threshold"] += .1
        self.assertCode("alarm_consistency")

    def test_missing_alarm_injection(self):
        self.p["alarms"].pop()
        self.assertCode("missing_alarm")

    def test_wrong_edge_injection(self):
        self.scene["edges"][0]["to"] = self.scene["widgets"][-1]["deviceId"]
        self.assertCode("edge_consistency")

    def test_requirement_threshold_mismatch(self):
        p = next(p for p in self.p["points"] if p["id"] == "TANK01.LEVEL")
        p["alarmLow"] = .8
        rows = assurance.requirement_thresholds(self.p)
        self.assertTrue(any(r["status"] == "needs_review" and "TANK01.LEVEL" in r["pointIds"] for r in rows))

    def test_threshold_unmatched_and_unit_mismatch(self):
        self.p["requirement"] = "清水池液位低于120cm时告警；神秘参数高于8时告警。"
        rows = assurance.requirement_thresholds(self.p)
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["status"] == "needs_review" for r in rows))

    def test_semantic_fingerprint(self):
        p2 = engine.generate(sample(), mode="offline")
        self.assertEqual(assurance.fingerprint(assurance.configuration(self.p)), assurance.fingerprint(assurance.configuration(p2)))
        self.assertEqual(assurance.changes(self.p, p2)["count"], 0)

    def test_ai_inverted_alarms_rejected(self):
        baseline = self.p["points"][0]
        cfg = {"configured": True, "model": "mock-review", "base": "http://127.0.0.1", "key": ""}
        with patch.object(engine.ai, "get_config", return_value=cfg), patch.object(engine.ai, "status", return_value={"configured": True}), patch.object(engine.ai, "request_plan", return_value={"alarms": [{"pointId": baseline["id"], "low": 10.8, "high": 9.2}]}):
            p = engine.generate(sample(), mode="auto")
        self.assertEqual(p["points"][0]["alarmLow"], baseline["alarmLow"])
        self.assertEqual(p["points"][0]["alarmHigh"], baseline["alarmHigh"])
        self.assertTrue(p["aiDecisions"]["rejectedAlarms"])
        self.assertTrue(p["audit"]["ok"])


class WorkflowHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.old_projects, cls.old_flow = server.PROJECTS_DIR, server.FLOW
        server.PROJECTS_DIR = Path(cls.tmp.name) / "data/projects"
        server.PROJECTS_DIR.mkdir(parents=True)
        server.FLOW = workflow.Workflow(Path(cls.tmp.name), server.load_project, server.save_project, server._PROJECT_LOCK)
        cls.httpd = server.Server(("127.0.0.1", 0), server.Handler)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = "http://127.0.0.1:" + str(cls.httpd.server_address[1])

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        server.PROJECTS_DIR, server.FLOW = cls.old_projects, cls.old_flow
        cls.tmp.cleanup()

    def request(self, method, path, body=None, expected=200, raw=False):
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.base + path, data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=8) as response:
                status, result = response.status, response.read()
        except urllib.error.HTTPError as exc:
            status, result = exc.code, exc.read()
        self.assertEqual(status, expected, result.decode("utf-8", errors="replace")[:1000])
        return result if raw else json.loads(result)

    def create(self, extras=None):
        return self.request("POST", "/api/generate", dict(sample(), mode="offline", **(extras or {})), 201)["project"]

    def test_complete_revision_review_restore_lifecycle(self):
        p = self.create()
        path = "/api/projects/" + p["id"]
        original = copy.deepcopy(p["rawInputs"])
        inp = copy.deepcopy(original)
        inp["points"][0]["alarmHigh"] = 10.6
        preview = self.request("POST", path + "/preview", {"baseRevision": 1, "input": inp, "mode": "offline", "note": "调整进线告警阈值"})
        self.assertGreater(preview["diff"]["count"], 0)
        self.assertEqual(self.request("GET", path)["project"]["revision"], 1)
        candidate = preview["project"]["configurationFingerprint"]
        committed = self.request("POST", path + "/commit", {"draftId": preview["draftId"], "baseRevision": 1})["project"]
        self.assertEqual(committed["revision"], 2)
        self.assertEqual(committed["configurationFingerprint"], candidate)
        self.assertEqual(committed["review"]["status"], "pending")
        confirmed = self.request("POST", path + "/review", {"baseRevision": 2, "reviewer": "自动化验收", "note": "测试用复核记录，不代表工程师验收", "acknowledged": True})["project"]
        self.assertEqual(confirmed["review"]["status"], "confirmed")
        history = self.request("GET", path + "/history")["history"]
        self.assertEqual([r["revision"] for r in history], [2, 1])
        restore = self.request("POST", path + "/preview", {"baseRevision": 2, "restoreRevision": 1, "note": "测试还原第一版"})
        restored = self.request("POST", path + "/commit", {"baseRevision": 2, "draftId": restore["draftId"]})["project"]
        self.assertEqual(restored["revision"], 3)
        self.assertEqual(restored["review"]["status"], "pending")
        self.assertEqual(restored["rawInputs"], original)

    def test_conflicting_commit_is_rejected(self):
        p = self.create()
        path = "/api/projects/" + p["id"]
        body = {"baseRevision": 1, "note": "并发窗口修改测试"}
        a = self.request("POST", path + "/preview", body)
        b = self.request("POST", path + "/preview", body)
        self.request("POST", path + "/commit", {"baseRevision": 1, "draftId": a["draftId"]})
        self.request("POST", path + "/commit", {"baseRevision": 1, "draftId": b["draftId"]}, 409)
        self.assertEqual(self.request("GET", path)["project"]["revision"], 2)

    def test_review_requires_acknowledgment(self):
        p = self.create()
        self.request("POST", "/api/projects/" + p["id"] + "/review", {"baseRevision": 1, "reviewer": "测试", "note": "测试不可跳过复核确认"}, 422)

    def test_preview_token_expiry(self):
        p = self.create()
        path = "/api/projects/" + p["id"]
        d = self.request("POST", path + "/preview", {"baseRevision": 1, "note": "过期预览测试"})
        server.FLOW.drafts[d["draftId"]]["time"] -= 901
        self.request("POST", path + "/commit", {"baseRevision": 1, "draftId": d["draftId"]}, 409)

    def test_evidence_archive_integrity(self):
        p = self.create()
        raw = self.request("GET", "/api/projects/" + p["id"] + "/evidence", raw=True)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            manifest = json.loads(z.read("manifest.json"))
            self.assertEqual(manifest["appVersion"], server.VERSION)
            self.assertIn(server.VERSION, z.read("README.txt").decode("utf-8"))
            import hashlib
            for name, expected in manifest["files"].items():
                self.assertEqual(hashlib.sha256(z.read(name)).hexdigest(), expected)
            self.assertEqual(json.loads(z.read("input.json")), p["rawInputs"])
            self.assertEqual(json.loads(z.read("audit.json"))["errors"], 0)

    def test_import_export_overrides(self):
        p = self.create({"overrides": {"pages": [{"id": "overview", "name": "人工修正总览"}], "bindings": []}})
        self.assertEqual(p["pages"][0]["name"], "人工修正总览")
        self.assertEqual(p["revision"], 1)
        self.assertEqual(p["review"]["status"], "pending")

    def test_invalid_overrides_do_not_save(self):
        before = len(list(server.PROJECTS_DIR.glob("*.json")))
        self.request("POST", "/api/generate", dict(sample(), mode="offline", overrides={"pages": [{"id": "ghost", "name": "不合法页面"}]}), 422)
        self.assertEqual(len(list(server.PROJECTS_DIR.glob("*.json"))), before)

    def test_invalid_json_nan_rejected(self):
        self.request("POST", "/api/generate", {"n": float("nan")}, 400)

    def test_runtime_non_finite_string_rejected(self):
        p = self.create()
        self.request("POST", "/api/projects/" + p["id"] + "/runtime", {"baseRevision": 1, "values": {"VFD01.FREQ": "NaN"}}, 400)
        self.assertEqual(self.request("GET", "/api/projects/" + p["id"])["project"]["liveValues"]["VFD01.FREQ"], 45)

    def test_runtime_commands_are_strict_and_atomic(self):
        p=self.create();path='/api/projects/'+p['id']
        for values in ({'VFD01.FREQ':60},{'VFD01.FREQ':'oops'},{'VFD01.FREQ':None},{'VFD01.FREQ':True},{'P01.RUN':2},{'G01.P':0},{'missing':0},{'VFD01.FREQ':20,'G01.P':0}):
            self.request('POST',path+'/runtime',{'baseRevision':1,'values':values},400)
            self.assertEqual(self.request('GET',path)['project']['liveValues'],p['liveValues'])
        self.request('POST',path+'/runtime',{'baseRevision':1,'values':{'VFD01.FREQ':25.12345}})
        self.assertEqual(self.request('GET',path)['project']['liveValues']['VFD01.FREQ'],25.12345)

    def test_stale_runtime_and_reset_are_rejected(self):
        p=self.create();path='/api/projects/'+p['id']
        draft=self.request('POST',path+'/preview',{'baseRevision':1,'note':'验证运行指令版本检查'})
        self.request('POST',path+'/commit',{'baseRevision':1,'draftId':draft['draftId']})
        for revision in (None,1,'2',True):
            self.request('POST',path+'/runtime',{'baseRevision':revision,'values':{'VFD01.FREQ':20}},409)
            self.request('POST',path+'/reset',{'baseRevision':revision},409)
        self.request('POST',path+'/runtime',{'baseRevision':2,'values':{'VFD01.FREQ':20}})
        self.request('POST',path+'/reset',{'baseRevision':2})

    def test_invalid_mode_cannot_trigger_generation(self):
        with patch.object(engine,'generate') as generate:
            self.request('POST','/api/generate',dict(sample(),mode='offine'),400)
            generate.assert_not_called()

    def test_local_host_and_mutation_origin(self):
        p=self.create();path='/api/projects/'+p['id']
        for method,headers,url in [('GET',{'Host':'unrelated.example'},'/api/health'),('DELETE',{'Origin':'https://unrelated.example'},path)]:
            req=urllib.request.Request(self.base+url,method=method,headers=headers)
            with self.assertRaises(urllib.error.HTTPError) as caught:urllib.request.urlopen(req,timeout=8)
            self.assertEqual(caught.exception.code,403)
        self.assertEqual(self.request('GET',path)['project']['id'],p['id'])
        with urllib.request.urlopen(self.base) as response:self.assertEqual(response.headers['Content-Security-Policy'],"frame-ancestors 'self'")

    def test_embedded_title_escaped(self):
        p = self.create()
        p["title"] = 'test" onload="bad'
        server.save_project(p)
        data = self.request("GET", "/api/projects/" + p["id"] + "/embed")
        self.assertIn("&quot;", data["snippet"])
        self.assertNotIn('onload="bad', data["snippet"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
