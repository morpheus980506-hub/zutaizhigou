"""Independent failure injection and complete HTTP revision lifecycle tests.

Run: python -m unittest discover -s tests -p test_engineering.py -v
All persistence is redirected to a temporary directory. No real model is called.
"""
import base64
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
from app import assurance, engine, workflow, governance, evaluation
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

    def review(self, project, revision=1):
        return self.request("POST", "/api/projects/" + project["id"] + "/review", {
            "baseRevision": revision, "reviewer": "自动化验收", "note": "核对测试配置后发布当前版本",
            "acknowledged": True, "reviewElapsedSeconds": 2})["project"]

    def create_ai_draft(self):
        baseline = self.create()
        candidate = copy.deepcopy(baseline)
        candidate["summary"] = candidate["summary"] + " AI 辅助补充说明。"
        governance.prepare_ai(candidate, baseline)
        server.save_project(candidate)
        return server.load_project(baseline["id"])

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

    def test_standard_package_http_round_trip_creates_pending_draft(self):
        p = self.create({"overrides": {"pages": [{"id": "overview", "name": "成果包人工总览"}], "bindings": []}})
        self.review(p)
        raw = self.request("GET", "/api/projects/" + p["id"] + "/package", raw=True)
        imported = self.request("POST", "/api/import/package", {"archiveBase64": base64.b64encode(raw).decode("ascii")})
        self.assertFalse(imported["source"]["reviewInherited"])
        created = self.request("POST", "/api/generate", dict(imported["input"], mode="offline", overrides=imported["overrides"]), 201)["project"]
        self.assertNotEqual(created["id"], p["id"])
        self.assertEqual(created["pages"][0]["name"], "成果包人工总览")
        self.assertEqual(created["review"]["status"], "pending")
        self.assertEqual(created["publication"]["status"], "draft")
        self.request("GET", "/api/projects/" + created["id"] + "/embed", expected=403)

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

    def test_publication_gate_and_revision_invalidation(self):
        p = self.create(); path = "/api/projects/" + p["id"]
        self.request("GET", path + "/embed", expected=403)
        self.request("GET", "/embed/" + p["id"], expected=403, raw=True)
        self.request("GET", "/portal-demo/" + p["id"], expected=403, raw=True)
        self.request("GET", "/preview/" + p["id"], raw=True)
        published = self.review(p)
        self.assertEqual(published["review"]["reviewElapsedSeconds"], 2)
        self.request("GET", path + "/embed")
        self.request("GET", "/embed/" + p["id"], raw=True)
        draft = self.request("POST", path + "/preview", {"baseRevision": 1, "note": "验证修改后发布自动失效"})
        self.request("POST", path + "/commit", {"baseRevision": 1, "draftId": draft["draftId"]})
        self.request("GET", path + "/embed", expected=403)

    def test_publication_fingerprint_detects_configuration_change(self):
        p = self.create(); self.review(p)
        changed = server.load_project(p["id"]); changed["title"] = "复核后被改变的标题"
        server.save_project(changed)
        self.request("GET", "/api/projects/" + p["id"] + "/embed", expected=403)

    def test_ai_suggestions_require_complete_human_decisions(self):
        p = self.create_ai_draft(); path = "/api/projects/" + p["id"]
        sid = p["aiSuggestions"][0]["id"]
        self.request("POST", path + "/review", {"baseRevision": 1, "reviewer": "测试", "note": "不能跳过建议处理", "acknowledged": True}, 422)
        self.request("POST", path + "/ai-decisions", {"baseRevision": 1, "reviewer": "测试", "decisions": []}, 422)
        self.request("POST", path + "/ai-decisions", {"baseRevision": 1, "reviewer": "测试", "decisions": [{"id": sid, "status": "rejected", "reason": ""}]}, 422)
        resolved = self.request("POST", path + "/ai-decisions", {"baseRevision": 1, "reviewer": "测试", "decisions": [{"id": sid, "status": "accepted", "reason": "语义说明准确"}]})["project"]
        self.assertEqual(resolved["revision"], 2)
        self.assertEqual(resolved["aiReview"]["accepted"], 1)
        self.assertEqual(resolved["publication"]["status"], "draft")
        self.review(resolved, 2)
        self.request("GET", path + "/embed")

    def test_ai_reject_and_modify_restore_or_apply_explicit_value(self):
        rejected = self.create_ai_draft(); sid = rejected["aiSuggestions"][0]["id"]
        original = rejected["aiSuggestions"][0]["before"]
        result = self.request("POST", "/api/projects/" + rejected["id"] + "/ai-decisions", {"baseRevision": 1, "reviewer": "测试", "decisions": [{"id": sid, "status": "rejected", "reason": "不需要补充说明"}]})["project"]
        self.assertEqual(result["summary"], original)
        modified = self.create_ai_draft(); sid = modified["aiSuggestions"][0]["id"]
        result = self.request("POST", "/api/projects/" + modified["id"] + "/ai-decisions", {"baseRevision": 1, "reviewer": "测试", "decisions": [{"id": sid, "status": "modified", "modified": "人工确认的工程摘要", "reason": "压缩模型表述"}]})["project"]
        self.assertEqual(result["summary"], "人工确认的工程摘要")

    def test_alarm_override_updates_raw_input_and_rules(self):
        p = self.create({"overrides": {"points": [{"id": "G01.P", "alarmLow": None, "alarmHigh": 300}]}})
        point = next(row for row in p["points"] if row["id"] == "G01.P")
        raw = next(row for row in p["rawInputs"]["points"] if row["deviceId"] == "G01" and row["tag"] == "P")
        self.assertEqual((point["alarmLow"], point["alarmHigh"]), (None, 300.0))
        self.assertEqual(raw["alarmHigh"], 300.0)
        self.assertTrue(any(a["pointId"] == "G01.P" and a["threshold"] == 300 for a in p["alarms"]))
        self.assertFalse(any(a["pointId"] == "G01.P" and a["type"] == "low" for a in p["alarms"]))
        before = len(list(server.PROJECTS_DIR.glob("*.json")))
        self.request("POST", "/api/generate", dict(sample(), mode="offline", overrides={"points": [{"id": "G01.P", "alarmLow": 410, "alarmHigh": 420}]}), 422)
        self.assertEqual(len(list(server.PROJECTS_DIR.glob("*.json"))), before)

    def test_incremental_impact_distinguishes_threshold_and_semantic_changes(self):
        p = self.create(); path = "/api/projects/" + p["id"]
        threshold_input = copy.deepcopy(p["rawInputs"])
        next(row for row in threshold_input["points"] if row["deviceId"] == "G01" and row["tag"] == "P")["alarmHigh"] = 340
        preview = self.request("POST", path + "/preview", {"baseRevision": 1, "input": threshold_input, "mode": "offline", "note": "仅调整功率告警阈值"})
        impact = preview["project"]["lastImpact"]
        self.assertIn("overview", impact["affectedPages"]); self.assertIn("trend", impact["affectedPages"])
        self.assertIn("electrical", impact["unaffectedPages"]); self.assertIn("process", impact["unaffectedPages"])
        before_scene = next(pg for pg in p["pages"] if pg["id"] == "process")
        after_scene = next(pg for pg in preview["project"]["pages"] if pg["id"] == "process")
        self.assertEqual(before_scene, after_scene)
        semantic_input = copy.deepcopy(p["rawInputs"])
        next(row for row in semantic_input["points"] if row["deviceId"] == "G01" and row["tag"] == "P")["name"] = "进线总有功功率"
        preview = self.request("POST", path + "/preview", {"baseRevision": 1, "input": semantic_input, "mode": "offline", "note": "修改点位名称联动场景"})
        self.assertIn("process", preview["project"]["lastImpact"]["affectedPages"])
        self.assertIn("electrical", preview["project"]["lastImpact"]["affectedPages"])

    def test_embedded_title_escaped(self):
        p = self.create()
        p["title"] = 'test" onload="bad'
        server.save_project(p)
        self.review(p)
        data = self.request("GET", "/api/projects/" + p["id"] + "/embed")
        self.assertIn("&quot;", data["snippet"])
        self.assertNotIn('onload="bad', data["snippet"])


class EvaluationTests(unittest.TestCase):
    def test_three_group_mock_and_optional_cost(self):
        baseline = engine.generate(sample(), mode="offline")
        enhanced = copy.deepcopy(baseline); enhanced["engine"] = dict(baseline["engine"], mode="ai")
        pure_draft = {"name": "纯模型实验", "industry": "测试", "requirement": "监测压力",
                      "devices": [{"id": "D1", "name": "压力表"}], "connections": [],
                      "points": [{"deviceId": "D1", "tag": "P", "name": "压力", "kind": "measure", "min": 0, "max": 10}],
                      "pages": [{"id": "overview", "name": "总览", "kind": "overview", "kpis": ["D1.P"]}],
                      "alarms": [{"pointId": "D1.P", "type": "high", "threshold": 8}]}
        pure_draft['devices'] = copy.deepcopy(baseline['devices'])
        pure_draft['points'] = copy.deepcopy(baseline['points'])
        pure_draft['pages'][0]['kpis'] = [baseline['points'][0]['id']]
        pure_draft['alarms'] = []
        def fake_generate(payload, mode="auto", telemetry=None, model_config=None):
            if telemetry is not None: telemetry.update({"usage": {"total_tokens": 100}, "success": True})
            return copy.deepcopy(enhanced if mode == "auto" else baseline)
        def fake_pure(payload, telemetry=None, cfg=None):
            telemetry.update({"usage": {"total_tokens": 50}, "success": True})
            return copy.deepcopy(pure_draft)
        with patch.object(evaluation.ai, "status", return_value={"configured": True}), \
             patch.object(evaluation.ai, "get_config", return_value={"configured": True, "base": "http://localhost", "model": "mock", "key": ""}), \
             patch.object(evaluation.engine, "generate", side_effect=fake_generate), \
             patch.object(evaluation.ai, "request_pure_generation", side_effect=fake_pure):
            result = evaluation.compare_three(sample(), .02)
        self.assertTrue(result["baseline"]["firstGenerationSuccess"])
        self.assertTrue(result["enhanced"]["firstGenerationSuccess"])
        self.assertTrue(result["pureModel"]["firstGenerationSuccess"])
        self.assertEqual(result["pureModel"]["bindingAccuracy"], 1.0)
        self.assertAlmostEqual(result["enhanced"]["estimatedCost"], .002)
        self.assertAlmostEqual(result["pureModel"]["estimatedCost"], .001)
        self.assertFalse(result["pureModel"]["artifactRetained"])
        self.assertEqual(result["experiment"]["runsPerGroup"], 1)
        self.assertTrue(result["startedAt"] and result["finishedAt"])
        for key in ("baseline", "enhanced", "pureModel"):
            self.assertTrue(result[key]["startedAt"] and result[key]["finishedAt"])

    def test_pure_model_bad_binding_is_not_repaired(self):
        draft = {"name": "x", "industry": "x", "requirement": "x", "devices": [{"id": "D1"}], "connections": [],
                 "points": [{"deviceId": "D1", "tag": "P"}], "pages": [{"id": "overview", "name": "总览", "kpis": ["GHOST.P"]}], "alarms": []}
        result = evaluation.assess_pure_model(draft)
        self.assertFalse(result["ok"]); self.assertEqual(result["bindingAccuracy"], 0)
        self.assertIn("GHOST.P", result["issues"][0]["message"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
