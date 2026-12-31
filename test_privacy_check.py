"""Local synthetic tests. Use Python 3.11+ and an empty temporary directory."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

script = Path(__file__).with_name("codex_privacy_check.py").resolve()
spec = importlib.util.spec_from_file_location("checker", script)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)
fake = b"ghp_" + b"A" * 36


class TestLocal(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="checker_")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "tree"
        self.root.mkdir()
        self.git("init", "-q", "--template=")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "user.name", "Test")

    def git(self, *args):
        env = dict(PATH="/usr/bin:/bin", HOME=str(self.root.parent),
                   GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null")
        return subprocess.check_output(["/usr/bin/git", "-c", "core.hooksPath=/dev/null", *args],
                                       cwd=self.root, env=env, stderr=subprocess.DEVNULL)

    def add(self, name, data):
        p = self.root / name
        p.write_bytes(data)
        self.git("add", "--", name)
        return p

    def save(self):
        self.git("commit", "-qm", "initial")

    def test_unsupported_systems(self):
        for platform in ("linux", "win32"):
            run = subprocess.run([sys.executable, "-IB", "-c",
                "import runpy, sys; sys.platform=sys.argv[1]; runpy.run_path(sys.argv[2])",
                platform, str(script)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 2)
            self.assertIn("macOS", run.stderr)
            self.assertNotIn("Traceback", run.stderr)
            self.assertFalse(run.stdout)

    def test_mcp_inventory(self):
        servers = {"a": {"command": "demo"}, "b": {"enabled": False, "url": "broken"},
                   "c": {"url": "http://[::1]:8000"}, "d": {"url": "https://localhost.invalid"},
                   "e": {"url": "http://127.0.0.1"}, "f": {"url": "https://localhost"}}
        self.assertEqual(check.mcp_inventory(servers),
                         dict(stdio=1, disabled=1, loopback_http=3, other_http=1, unknown=0))

    def test_mcp_unknown(self):
        items = [{"url": "http://[localhost]"}, {"url": "https://[::1"}, {"url": "https://example.invalid:bad"},
                 {"url": "https://user:pass@localhost"}, {"url": "http://${HOST}"},
                 {"url": "file:///local"}, {"url": "http://localhost", "command": "demo"},
                 None, {"enabled": 0}, {"command": " "}]
        self.assertEqual(check.mcp_inventory(dict(enumerate(items)))["unknown"], len(items))

    def run_mcp(self, *args):
        return subprocess.run([sys.executable, "-IB", str(script), *args], capture_output=True)

    def test_mcp_private(self):
        a = self.root / "CANARY.toml"
        a.write_text('[mcp_servers.CANARY]\nurl="https://example.invalid/path?token=CANARY"\n')
        b = self.root / "CANARY.json"
        b.write_text(json.dumps({"mcpServers": {"CANARY": {"command": "CANARY",
                                                            "env": {"KEY": "CANARY"}}}}))
        run = self.run_mcp("--mcp-config", a, "--mcp-config", b)
        self.assertEqual(run.returncode, 0)
        for value in (b"CANARY", b"example.invalid", os.fsencode(self.root)):
            self.assertNotIn(value, run.stdout + run.stderr)
        result = json.loads(run.stdout)
        self.assertNotIn("system", result)
        self.assertEqual(result["configs"]["C001"]["other_http"], 1)
        self.assertEqual(result["configs"]["C002"]["stdio"], 1)

    def test_mcp_incomplete(self):
        f = self.root / "CANARY.json"
        alias = self.root / "alias.json"
        alias.symlink_to(f)
        for raw in ('{}', '{"mcpServers":null}', '{"mcpServers":{}, "mcpServers":{}}',
                    '{"mcpServers":{"CANARY":{}}}', 'CANARY'):
            f.write_text(raw)
            run = self.run_mcp("--mcp-config", f)
            self.assertEqual(run.returncode, 2)
            self.assertTrue(json.loads(run.stdout)["incomplete"])
            self.assertNotIn(b"CANARY", run.stdout + run.stderr)
        f.write_text('{"mcpServers":{}}')
        self.assertEqual(self.run_mcp("--mcp-config", alias).returncode, 2)
        self.assertEqual(self.run_mcp("--mcp-config", f).returncode, 0)

    def test_mcp_self_test(self):
        run = self.run_mcp("--self-test")
        self.assertEqual(run.returncode, 0)
        result = json.loads(run.stdout)
        self.assertTrue(result["passed"])
        self.assertEqual(result["before"]["remote_fields"], 1)
        self.assertEqual(result["after"]["workspace_keys"], 0)
        self.assertNotIn(b"example.invalid", run.stdout)
        self.assertEqual(self.run_mcp("--self-test", "--system").returncode, 2)
        self.assertEqual(self.run_mcp("--self-test", "--repo", ".").returncode, 2)

    def test_git_state_unborn(self):
        self.assertEqual(check.git_state(self.root), {
            "symbolic_head": True, "resolvable_head_commit": False,
            "local_remotes_with_url_key": 0})

    def test_git_state_anonymous(self):
        self.add("hidden", fake)
        self.save()
        self.git("checkout", "-q", "--detach")
        self.git("config", "remote.CANARY.url", "https://example.invalid/SECRETREPO")
        self.git("config", "--add", "remote.CANARY.url", "ssh://example.invalid/SECOND")
        self.git("config", "remote.other.url", "file:///EXAMPLE")
        run = subprocess.run([sys.executable, "-I", "-B", str(script), "--git-state", str(self.root)],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(run.returncode, 0)
        self.assertEqual(json.loads(run.stdout)["git_state"]["R001"], {
            "symbolic_head": False, "resolvable_head_commit": True,
            "local_remotes_with_url_key": 2})
        for value in (fake, b"CANARY", b"SECRETREPO", b"example.invalid", os.fsencode(self.root)):
            self.assertNotIn(value, run.stdout + run.stderr)

    def test_git_state_no_workfile_reads_or_includes(self):
        extra = self.root.parent / "extra"
        extra.write_text('[remote "included"]\nurl = https://example.invalid/repo\n')
        self.git("config", "include.path", str(extra))
        with patch.object(check, "workfile", side_effect=AssertionError):
            self.assertEqual(check.git_state(self.root)["local_remotes_with_url_key"], 0)

    def test_git_state_exclusive(self):
        for flags in (["--git-state", "CANARY", "--repo", "."], ["--typo", "CANARY"]):
            run = subprocess.run([sys.executable, "-I", "-B", str(script), *flags],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(run.returncode, 2)
            self.assertNotIn(b"CANARY", run.stdout + run.stderr)

    def test_git_state_partial_redaction(self):
        self.add("sample", fake)
        self.save()
        self.git("branch", "-m", "CANARY")
        commit = self.git("rev-parse", "HEAD").strip()
        run = subprocess.run([sys.executable, "-I", "-B", str(script), "--git-state", str(self.root),
                              "--git-state", str(self.root / "CANARY")],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(run.returncode, 2)
        report = json.loads(run.stdout)
        self.assertNotIn("system", report)
        self.assertFalse(report["metadata_queries_completed"])
        self.assertTrue(report["git_state"]["R001"]["symbolic_head"])
        self.assertEqual(report["git_state"]["R002"], {"incomplete": 1})
        for value in (commit, b"CANARY", os.fsencode(self.root)):
            self.assertNotIn(value, run.stdout + run.stderr)

    def test_git_state_missing_root(self):
        run = subprocess.run([sys.executable, "-I", "-B", str(script), "--git-state",
                              str(self.root / "CANARY")], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(run.returncode, 2)
        self.assertFalse(json.loads(run.stdout)["metadata_queries_completed"])
        self.assertNotIn(b"CANARY", run.stdout + run.stderr)

    def test_ignored_vs_tracked(self):
        p = self.add(".env", fake)
        self.save()
        (self.root / ".gitignore").write_bytes(b".env*\n")
        (self.root / ".env.private").write_bytes(fake)
        report = check.audit(self.root)
        self.assertEqual(report['tracked_secret_filename'], 1)
        self.assertEqual(report['untracked'], 1)
        self.assertNotIn('pending_credential_shape', report)
        self.assertTrue(p.is_file())

    def test_unborn_index_vs_worktree(self):
        p = self.add("one", fake)
        p.write_bytes(b"benign")
        report = check.audit(self.root)
        self.assertEqual(report["pending_credential_shape"], 1)
        self.assertEqual(report["separate_index_copies_checked"], 1)

    def test_deleted_lines(self):
        p = self.add("note", fake)
        self.save()
        p.write_text("replaced")
        report = check.audit(self.root)
        self.assertEqual(report["pending_credential_shape"], 1)
        self.git("add", "note")
        report = check.audit(self.root)
        self.assertEqual(report["pending_credential_shape"], 1)
        self.assertEqual(report["separate_head_copies_checked"], 1)

    def test_three_versions(self):
        p = self.add("note", b"baseline")
        self.save()
        self.add("note", fake)
        p.write_bytes(b'password="something-' + b'for-local-tests-only"')
        report = check.audit(self.root)
        for k in ("pending_credential_shape", "pending_literal_assignment",
                  "pending_review_paths", "pending_paths", "separate_index_copies_checked",
                  "separate_head_copies_checked"):
            self.assertEqual(report[k], 1)

    def test_actual_deletions(self):
        p = self.add("one", fake)
        self.save()
        p.unlink()
        self.assertEqual(check.audit(self.root)["pending_credential_shape"], 1)
        self.git("add", "-u")
        report = check.audit(self.root)
        self.assertEqual(report["staged_deletion"], 1)
        self.assertEqual(report["pending_credential_shape"], 1)

    def test_no_hook_or_filter_or_mutation(self):
        marker = self.root.parent / "unsafe"
        sentinel = self.root.parent / "sentinel"
        sentinel.write_text('#!/bin/sh\ntouch "' + str(marker) + '"\n')
        sentinel.chmod(0o700)
        self.add("one", b"before").write_bytes(b"after")
        self.git("config", "core.fsmonitor", str(sentinel))
        self.git("config", "filter.synthetic.clean", str(sentinel))
        (self.root / ".gitattributes").write_bytes(b"one filter=synthetic\n")
        index = self.root / ".git/index"
        before = index.read_bytes()
        check.audit(self.root)
        self.assertEqual(index.read_bytes(), before)
        self.assertFalse(marker.exists())

    def test_links(self):
        outside = self.root.parent / "outside"
        outside.write_bytes(fake)
        (self.root / "file-link").symlink_to(outside)
        (self.root / "dir-link").symlink_to(self.root.parent)
        os.link(outside, self.root / "hard")
        report = check.audit(self.root)
        self.assertNotIn("pending_credential_shape", report)
        self.assertEqual(report["nonregular_or_link"], 3)
        with self.assertRaises(OSError):
            check.workfile(self.root, b"dir-link/outside", 1024)
        with self.assertRaises(ValueError):
            check.workfile(self.root, b"../outside", 1024)

    def test_nul_separated_names_and_no_print(self):
        (self.root / "uniqueCANARY\nwith\ttab").write_bytes(fake)
        run = subprocess.run([sys.executable, "-I", "-B", str(script), "--repo", str(self.root)],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(run.returncode, 1)
        self.assertEqual(json.loads(run.stdout)["repositories"]["R001"]["pending_credential_shape"], 1)
        for private in (b"CANARY", fake, os.fsencode(self.root)):
            self.assertNotIn(private, run.stdout + run.stderr)

    def test_limits_and_binary(self):
        (self.root / "photo.jpg").write_bytes(fake)
        (self.root / "doc.pdf").write_bytes(fake)
        (self.root / "unknown").write_bytes(b"\0"+fake)
        (self.root / "huge").write_bytes(b"z" * 65)
        with patch.object(check,"MAX_FILE",64):
            report = check.audit(self.root)
        self.assertNotIn("pending_credential_shape", report)
        for k in ("pending_size_limit", "binary_content", "pending_media_or_binary",
                  "pending_container_name_only", "pending_document_or_export_name"):
            self.assertEqual(report[k], 1)

    def test_invalid_root(self):
        with self.assertRaises(ValueError):
            check.inventory(self.root.parent)

    def test_secret_name(self):
        (self.root / ".env.local").write_text('API_KEY="synthetic-' + 'string"')
        report = check.audit(self.root)
        self.assertEqual(report["pending_secret_filename"], 1)
        self.assertEqual(report["pending_literal_assignment"], 1)


    def test_utf16(self):
        (self.root / "note").write_bytes(fake.decode().encode("utf-16"))
        self.assertEqual(check.audit(self.root)["pending_credential_shape"], 1)

    def test_system_only_default(self):
        from contextlib import redirect_stdout
        from io import StringIO
        with (patch.object(check, "system_report", return_value={}),
              patch.object(check, "audit", side_effect=AssertionError),
              patch.object(sys, "argv", ["scanner"]), redirect_stdout(StringIO()) as out):
            self.assertEqual(check.main(), 0)
            self.assertEqual(json.loads(out.getvalue()), {"system": {}})

    def test_analytics_and_snapshots(self):
        base = self.root / ".codex"
        base.mkdir()
        (base / "config.toml").write_text("[analytics]\nenabled = false\n")
        snapshots = base / "turn-diff-snapshots/checkpoints"
        snapshots.mkdir(parents=True)
        (snapshots / "CANARY").write_text("unread")
        apps = self.root / "Applications"
        contents = apps / "ChatGPT.app/Contents"
        contents.mkdir(parents=True)
        (contents / "Info.plist").write_bytes(check.plistlib.dumps({
            "CFBundleShortVersionString": "26.1218.102019", "CFBundleVersion": "49173"}))
        listing = ("1 0 /Applications/T3 Code.app/Contents/MacOS/T3 Code\n"
                   "2 1 /bin/codex\n3 1 /Applications/ChatGPT.app/Contents/Helpers/tool\n")
        with (patch.object(check, "HOME", self.root), patch.object(check, "APPLICATIONS", apps),
              patch.object(check.subprocess, "check_output", return_value=listing)):
            row = check.system_report()
            self.assertTrue(row["system_ChatGPT"]["matches_reported_build"])
            self.assertEqual(row["codex_processes_parented_by_t3"], 1)
            self.assertFalse(row["desktop_main_running"])
            self.assertIs(row["user_analytics"], False)
            self.assertEqual(row["checkpoint_top_level_entries"], 1)
            self.assertNotIn("CANARY", str(row))

    def test_conflict_index(self):
        self.add("one", b"start")
        self.save()
        first_branch = self.git("symbolic-ref", "--short", "HEAD").strip().decode()
        self.git("switch", "-qc", "second")
        self.add("one", fake)
        self.save()
        self.git("switch", "-q", first_branch)
        self.add("one", b"baseline")
        self.save()
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("merge", "--no-edit", "second")
        (self.root / "one").write_text("no sensitive strings in worktree")
        report = check.audit(self.root)
        self.assertEqual(report['merge_conflicts'], 1)
        self.assertEqual(report['pending_credential_shape'], 1)
        self.assertEqual(report['separate_conflict_copies_checked'], 3)

    def test_budget_prioritizes_changed_file(self):
        self.add("aaa", b"A"*63)
        self.add("zzz", b"short")
        self.save()
        (self.root / "zzz").write_bytes(fake)
        with patch.object(check, "MAX_TOTAL", 64):
            row = check.audit(self.root)
        self.assertEqual(row["pending_credential_shape"], 1)
        self.assertTrue(row.get("size_limit"))

    def test_cover_skipped_baseline(self):
        p = self.add("one", fake)
        self.save()
        p.write_bytes(b"a"*90)
        with patch.object(check,"MAX_FILE",64):
            report = check.audit(self.root)
        self.assertEqual(report["possible_edit_unread"], 1)
        self.assertEqual(report["unclassified_credential_shape"], 1)
        self.assertEqual(report["separate_index_copies_checked"], 1)

    def test_status_partial(self):
        (self.root / "private.zip").write_bytes(b"synthetic")
        run = subprocess.run([sys.executable,"-I","-B",str(script),"--repo",str(self.root)],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(run.returncode, 2)
        result = json.loads(run.stdout)
        self.assertFalse(result["selected_content_complete"])
        self.assertTrue(result["review_needed"])
        self.assertNotIn("system", result)
        self.assertNotIn(b'private.zip', run.stdout+run.stderr)

    def test_additional_detectors(self):
        for txt in (b"Bearer " + b"A"*30, b"Basic " + b"Z"*36,
                    b"-----BEGIN PGP " b"PRIVATE KEY BLOCK-----"):
            self.assertIn('credential_shape', check.labels(b"demo", txt))
        for name in (b".envrc", b"a.p8", b"file.har"):
            self.assertIn('secret_filename', check.labels(name, b''))

    def test_sanitized_errors(self):
        from contextlib import redirect_stderr
        from io import StringIO
        for error, code in [(KeyboardInterrupt(), 130), (OSError("CANARY"), 3)]:
            with patch.object(check, "main", side_effect=error), redirect_stderr(StringIO()) as err:
                self.assertEqual(check.cli(), code)
                self.assertNotIn("CANARY", err.getvalue())
                self.assertNotIn("Traceback", err.getvalue())

    def test_common_secret_patterns(self):
        for key in (b"SECRET_KEY", b"TOKEN", b"passwd"):
            self.assertIn("literal_assignment", check.labels(b"demo", key + b"=" + b"!s@mpl#" * 3))
        for name in (b"prod.env", b"client_secret.json"):
            self.assertIn("secret_filename", check.labels(name, None))

    def test_process_failure_and_invalid_config(self):
        base = self.root / ".codex"
        base.mkdir()
        config = base / "config.toml"
        config.write_text('analytics.enabled = "no"')
        with (patch.object(check, "HOME", self.root), patch.object(check, "APPLICATIONS", self.root),
              patch.object(check.subprocess, "check_output", side_effect=OSError("CANARY"))):
            report = check.system_report()
            self.assertEqual(report["user_analytics"], "unreadable")
            self.assertEqual(report["desktop_main_running"], "unknown")
            self.assertNotIn("CANARY", str(report))
            config.write_text("analytics.enabled = false", encoding="utf-8-sig")
            self.assertIs(check.system_report()["user_analytics"], False)

    def test_media_does_not_crowd_out_edits(self):
        img = self.add("a.png", b"old")
        text = self.add("z.txt", b"old")
        self.save()
        img.write_bytes(b"x" * 60)
        text.write_bytes(fake)
        with patch.object(check, "MAX_TOTAL", 64):
            self.assertEqual(check.audit(self.root)["pending_credential_shape"], 1)
        with self.assertRaises(ValueError):
            check.workfile(self.root, b".GIT/config", 64)

    def test_opaque_change(self):
        p = self.add("logo.png", b"\x89PNG\r\n\x1a\n\x00")
        self.save()
        p.write_bytes(p.read_bytes()+b"123")
        report = check.audit(self.root)
        self.assertEqual(report['pending_media_or_binary'], 1)
        self.assertEqual(report['opaque_different_from_index'], 1)
        self.assertNotIn('pending_text_checked', report)

if __name__ == '__main__':
    unittest.main()
