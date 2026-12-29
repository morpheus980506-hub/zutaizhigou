"""Recovery drills and failure injection; never touch the user's live store."""
import contextlib
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import warnings
import zipfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import engine, maintenance, workflow
import server


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.projects = self.root / "data/projects"
        self.history = self.root / "data/history"
        self.projects.mkdir(parents=True)
        self.p = engine.generate(json.loads((ROOT / "data/samples/pump_station.json").read_text(encoding="utf-8")), mode="offline")
        self.p["revision"] = 2
        self.name = self.p["id"] + ".json"
        self.raw = json.dumps(self.p, ensure_ascii=False, allow_nan=False).encode()
        (self.projects / self.name).write_bytes(self.raw)
        self.hist = self.history / self.p["id"]
        self.hist.mkdir(parents=True)
        old = dict(self.p, revision=1)
        (self.hist / "r000001.json").write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
        self.lock = threading.RLock()

    def backup(self):
        return maintenance.create(self.projects, self.history, self.lock, "1.0.0")[0]

    def edit_zip(self, change):
        with zipfile.ZipFile(io.BytesIO(self.backup())) as z:
            entries = {n:z.read(n) for n in z.namelist()}
        change(entries)
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as z:
            for n, raw in entries.items():
                z.writestr(n, raw)
        return stream.getvalue()

    def test_byte_exact_recovery_and_existing_source_unchanged(self):
        archive = self.backup()
        before = (self.projects / self.name).read_bytes()
        result = maintenance.restore(archive, self.root / "recovered")
        self.assertEqual(result["projects"], 1)
        self.assertEqual(result["history"], 1)
        self.assertEqual((self.root / "recovered/data/projects" / self.name).read_bytes(), before)
        self.assertEqual((self.root / "recovered/data/history" / self.p["id"] / "r000001.json").read_bytes(), (self.hist / "r000001.json").read_bytes())
        self.assertEqual((self.projects / self.name).read_bytes(), before)

    def test_excludes_credentials_temps_and_drafts(self):
        (self.root / "data/model-profiles.json").write_text('{"key":"example-secret"}')
        (self.root / "ai.env").write_text("AI_API_KEY=example-secret")
        (self.projects / "draft.tmp").write_text("unsaved")
        archive = self.backup()
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            self.assertEqual(set(z.namelist()), {"manifest.json", "projects/" + self.name, "history/" + self.p["id"] + "/r000001.json"})
            self.assertNotIn(b"example-secret", b"".join(z.read(n) for n in z.namelist()))

    def test_existing_target_never_overwritten_even_empty(self):
        target = self.root / "existing"
        target.mkdir()
        with self.assertRaises(maintenance.BackupError):
            maintenance.restore(self.backup(), target)
        self.assertEqual(list(target.iterdir()), [])
        (target / "keep.txt").write_text("keep")
        with self.assertRaises(maintenance.BackupError):
            maintenance.restore(self.backup(), target)
        self.assertEqual((target / "keep.txt").read_text(), "keep")

    def test_failure_rolls_back_new_target(self):
        target = self.root / "failed"
        rename = maintenance.os.rename
        count = 0
        def fail_second(*args):
            nonlocal count
            count += 1
            if count == 2:
                raise OSError("injected storage error")
            return rename(*args)
        with patch.object(maintenance.os, "rename", side_effect=fail_second):
            with self.assertRaises(OSError):
                maintenance.restore(self.backup(), target)
        self.assertFalse(target.exists())
        self.assertEqual(list(self.root.glob(".zc-recover-*")), [])
        self.assertEqual((self.projects / self.name).read_bytes(), self.raw)

    def test_zip_traversal_absolute_windows_and_credentials_rejected(self):
        for name in ("../escaped.json", "/absolute.json", "C:/file.json", "projects\\evil.json", "data/model-profiles.json"):
            with self.subTest(name=name):
                raw = self.edit_zip(lambda e:e.update({name:b"{}"}))
                with self.assertRaises(maintenance.BackupError):
                    maintenance.restore(raw, self.root / "bad-target")
                self.assertFalse((self.root / "bad-target").exists())

    def test_corrupt_zip_and_hash_rejected(self):
        for raw in (b"not zip", self.backup()[:50], self.edit_zip(lambda e:e.update({"projects/"+self.name:b"{}"}))):
            with self.assertRaises(maintenance.BackupError):
                maintenance.validate(raw)

    def test_missing_and_extra_manifest_entries_rejected(self):
        def missing(e):
            del e["history/" + self.p["id"] + "/r000001.json"]
        for change in (missing, lambda e:e.pop("manifest.json")):
            with self.assertRaises(maintenance.BackupError):
                maintenance.validate(self.edit_zip(change))

    def test_duplicate_and_symlink_members_rejected(self):
        raw = io.BytesIO(self.backup())
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(raw,"a") as z:
                z.writestr("manifest.json", "{}")
        with self.assertRaises(maintenance.BackupError):
            maintenance.validate(raw.getvalue())
        raw = io.BytesIO(self.backup())
        info = zipfile.ZipInfo("projects/pjt_0123456789.json")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        with zipfile.ZipFile(raw,"a") as z:
            z.writestr(info, "../escape")
        with self.assertRaises(maintenance.BackupError):
            maintenance.validate(raw.getvalue())

    def test_limits_apply_before_extraction(self):
        raw = self.backup()
        with patch.object(maintenance, "MAX_TOTAL", len(raw)-1):
            with self.assertRaises(maintenance.BackupError):
                maintenance.validate(raw)
        with patch.object(maintenance, "MAX_FILE", 10):
            with self.assertRaises(maintenance.BackupError):
                maintenance.validate(raw)
        with patch.object(maintenance, "MAX_FILES", 1):
            with self.assertRaises(maintenance.BackupError):
                maintenance.validate(raw)

    def test_rehashed_invalid_project_not_accepted(self):
        def change(entries):
            name = "projects/" + self.name
            p = copy.deepcopy(self.p)
            p["points"][0]["deviceId"] = "missing"
            entries[name] = json.dumps(p).encode()
            manifest = json.loads(entries["manifest.json"])
            manifest["files"][name] = {"bytes":len(entries[name]), "sha256":hashlib.sha256(entries[name]).hexdigest()}
            entries["manifest.json"] = json.dumps(manifest).encode()
        with self.assertRaises(maintenance.BackupError):
            maintenance.validate(self.edit_zip(change))

    def test_invalid_and_nonfinite_json_in_store_blocks_backup(self):
        for raw in (b"{}", b'{"id":NaN}', b"[]"):
            (self.projects / self.name).write_bytes(raw)
            with self.assertRaises(maintenance.BackupError):
                self.backup()

    def test_orphan_or_ahead_history_blocks_backup(self):
        (self.projects / self.name).unlink()
        with self.assertRaises(maintenance.BackupError):
            self.backup()
        (self.projects / self.name).write_bytes(self.raw)
        ahead = dict(self.p, revision=3)
        (self.hist / "r000003.json").write_text(json.dumps(ahead), encoding="utf-8")
        with self.assertRaises(maintenance.BackupError):
            self.backup()

    def test_empty_workspace_is_valid(self):
        empty = self.root / "empty"
        raw, result = maintenance.create(empty / "projects", empty / "history", self.lock, "1.0.0")
        self.assertEqual(result["projects"], 0)
        maintenance.restore(raw, self.root / "empty-recovery")
        self.assertTrue((self.root / "empty-recovery/data/projects").is_dir())

    def test_backup_uses_shared_writer_lock(self):
        attempted, finished = threading.Event(), threading.Event()
        def writer():
            attempted.set()
            with self.lock:
                changed = dict(self.p, title="并发修改后的名称")
                (self.projects / self.name).write_text(json.dumps(changed), encoding="utf-8")
            finished.set()
        thread = threading.Thread(target=writer)
        original = maintenance._project
        started = False
        def while_reading(raw, name):
            nonlocal started
            if not started:
                started = True
                thread.start()
                self.assertTrue(attempted.wait(1))
                self.assertFalse(finished.is_set())
            return original(raw, name)
        with patch.object(maintenance, "_project", side_effect=while_reading):
            archive = self.backup()
        thread.join(2)
        self.assertTrue(finished.is_set())
        files, _ = maintenance.validate(archive)
        self.assertEqual(files["projects/" + self.name], self.raw)
        self.assertNotEqual((self.projects / self.name).read_bytes(), self.raw)

    def test_readiness_does_not_claim_lan_or_field_ready(self):
        for profile in ("lan", "field"):
            report = maintenance.diagnose(self.projects, self.history, self.lock, "1.0.0", profile)
            self.assertFalse(report["automatedChecksPassed"])
            self.assertIn("identity_permissions", [c["code"] for c in report["checks"] if c["status"] == "blocked"])
        report = maintenance.diagnose(self.projects, self.history, self.lock, "1.0.0")
        self.assertTrue(report["automatedChecksPassed"])
        self.assertIn("manual", [c["status"] for c in report["checks"]])

    def test_unknown_format_and_boolean_version_rejected(self):
        def version(e):
            m = json.loads(e["manifest.json"])
            m["schemaVersion"] = True
            e["manifest.json"] = json.dumps(m).encode()
        with self.assertRaises(maintenance.BackupError):
            maintenance.validate(self.edit_zip(version))

    def test_missing_workspace_does_not_pass_diagnosis(self):
        report = maintenance.diagnose(self.root / "missing/projects", self.root / "missing/history", self.lock, "1.0.0")
        self.assertFalse(report["automatedChecksPassed"])


class MaintenanceHTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = server.PROJECTS_DIR, server.FLOW
        server.PROJECTS_DIR = Path(self.tmp.name) / "data/projects"
        server.PROJECTS_DIR.mkdir(parents=True)
        server.FLOW = workflow.Workflow(Path(self.tmp.name), server.load_project, server.save_project, server._PROJECT_LOCK)
        self.httpd = server.Server(("127.0.0.1",0),server.Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever,daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:" + str(self.httpd.server_address[1])

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        server.PROJECTS_DIR, server.FLOW = self.old
        self.tmp.cleanup()

    def test_http_backup_headers_and_validation(self):
        with urllib.request.urlopen(self.base + "/api/maintenance/backup") as r:
            self.assertEqual(r.headers["Cache-Control"], "no-store")
            self.assertIn("attachment;", r.headers["Content-Disposition"])
            self.assertEqual(maintenance.validate(r.read())[1]["projects"], 0)

    def test_profile_query_and_invalid_profile(self):
        with urllib.request.urlopen(self.base + "/api/maintenance?profile=field") as r:
            self.assertFalse(json.load(r)["report"]["automatedChecksPassed"])
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(self.base + "/api/maintenance?profile=invalid")
        self.assertEqual(e.exception.code, 400)

    def test_storage_error_returns_503(self):
        with patch.object(maintenance, "create", side_effect=OSError("injected file error")):
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(self.base + "/api/maintenance/backup")
            self.assertEqual(e.exception.code, 503)

    def test_broken_store_download_fails_instead_of_partial_success(self):
        (server.PROJECTS_DIR / "pjt_0123456789.json").write_text("{}")
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(self.base + "/api/maintenance/backup")
        self.assertEqual(e.exception.code, 422)

    def test_nonlocal_start_and_invalid_port_rejected_before_binding(self):
        for argv in (["--host","0.0.0.0"],["--host","192.0.2.1"],["--port","0"],["--port","65536"]):
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as e:
                    server.main(argv)
            self.assertEqual(e.exception.code,2)
        with patch.dict(os.environ, {"PORT":"invalid-port"}), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as e:
                server.main([])
            self.assertEqual(e.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
