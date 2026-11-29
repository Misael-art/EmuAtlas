"""F03/F02: ES-DE launch gate keeps its diagnosis and fails with a non-zero code."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.roms import romtool, esde_media


class EsdeLauncherTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.frontend = self.root / "frontend/ES-DE"
        self.frontend.mkdir(parents=True)
        launcher = Path(__file__).resolve().parents[3] / "frontend/ES-DE/launch.sh"
        shutil.copyfile(launcher, self.frontend / "launch.sh")
        (self.frontend / "structure-frontend.py").touch()

    def launch(self, *args):
        env = dict(os.environ, ESDE_DISPLAY_INDEX="1", ESDE_NONINTERACTIVE="1",
                   ESDE_APPDATA_DIR=str(self.frontend / "UserData"))
        return subprocess.run(["bash", str(self.frontend / "launch.sh"), *args], cwd=self.root,
                              env=env, capture_output=True, text=True, timeout=10)

    def test_launcher_repairs_aliases_and_checks_only_esde_library(self):
        tools = self.root / "tools/roms"
        tools.mkdir(parents=True)
        (tools / "romtool.py").write_text(
            "import sys\nfrom pathlib import Path\n"
            "if sys.argv[1:] == ['media', 'esde', 'aliases', 'ensure']:\n"
            "    Path('alias-ready').touch()\n"
            "else:\n"
            "    assert sys.argv[1:] == ['media', 'session', 'recover']\n"
            "    assert Path('esde-checked').is_file()\n"
            "    sys.exit('recovery-reached')\n"
        )
        (tools / "portable_emulator.py").write_text(
            "from pathlib import Path\n"
            "assert Path('alias-ready').is_file(), 'alias preparation must run first'\n"
            "Path('projection-ready').touch()\n"
        )
        (self.frontend / "configure-rom-directory.py").write_text(
            "import sys\nfrom pathlib import Path\n"
            "assert sys.argv[1:] == ['--check'], 'ES-DE must not preflight Skraper outputs'\n"
            "assert Path('projection-ready').is_file()\n"
            "Path('esde-checked').touch()\n"
        )
        result = self.launch()
        self.assertEqual(result.returncode, 1)
        self.assertIn("recovery-reached", result.stderr)

    def test_version_uses_appimage_extraction_without_preparing_library(self):
        appimage = self.frontend / "ES-DE_x64_SteamDeck.AppImage"
        appimage.write_text('#!/bin/sh\nprintf "%s\\n" "$TMPDIR" "$APPIMAGELAUNCHER_DISABLE" "$@"\n')
        appimage.chmod(0o755)
        result = self.launch("--version")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(),
                         [str(self.frontend), "1", "--appimage-extract-and-run", "--version"])
        self.assertFalse((self.frontend / "UserData").exists())


class EsdeValidateContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.media = self.root / "media"
        (self.media / "snes/box").mkdir(parents=True)
        (self.root / "home").mkdir()
        for attr, value in (("PROJECT_ROOT", self.root), ("MEDIA_DEST_ROOT", self.media),
                            ("OUTPUT_ROOT", self.root / "outputs"), ("OPS_ROOT", self.root / "outputs/ops")):
            patcher = patch.object(romtool, attr, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        home = patch.object(Path, "home", return_value=self.root / "home")
        home.start()
        self.addCleanup(home.stop)

    def run_cli(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = romtool.main(["media", "esde", "validate"])
        return code, json.loads(out.getvalue()), err.getvalue()

    def test_missing_alias_is_blocked_with_cause_and_exit_3(self):
        code, report, err = self.run_cli()
        self.assertEqual(code, 3)
        self.assertEqual(report["status"], "blocked")
        self.assertIn("snes/3dboxes precisa ser symlink relativo para box", report["issues"])
        self.assertIn("snes/3dboxes", err)

    def test_wrong_relative_alias_is_blocked(self):
        os.symlink("../snes/box", self.media / "snes/3dboxes")
        code, report, _ = self.run_cli()
        self.assertEqual(code, 3)
        self.assertTrue(report["issues"])

    def test_occupied_alias_directory_is_blocked(self):
        (self.media / "snes/3dboxes").mkdir()
        code, report, _ = self.run_cli()
        self.assertEqual(code, 3)

    def test_correct_alias_is_ready_and_exit_0(self):
        os.symlink("box", self.media / "snes/3dboxes")
        code, report, err = self.run_cli()
        self.assertEqual((code, report["status"], err), (0, "ready", ""))


class EsdeAliasFlowTests(EsdeValidateContractTests):
    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        api_patch = patch.object(romtool, "retrofe_processes_running", return_value=[])
        esde_patch = patch.object(romtool, "esde_processes_running", return_value=[])
        with api_patch, esde_patch, contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = romtool.main(list(argv))
        return code, json.loads(out.getvalue() or '{}')

    def test_ensure_creates_missing_alias_and_is_idempotent(self):
        (self.media / "snes/video").mkdir()
        code, first = self.run_main("media", "esde", "aliases", "ensure")
        self.assertEqual((code, first["status"]), (0, "verified"))
        self.assertEqual(os.readlink(self.media / "snes/3dboxes"), "box")
        self.assertEqual(os.readlink(self.media / "snes/videos"), "video")
        ops = sorted((self.root / "outputs/ops").iterdir())
        code, second = self.run_main("media", "esde", "aliases", "ensure")
        self.assertEqual((code, second["status"]), (0, "ready"))
        self.assertEqual(ops, sorted((self.root / "outputs/ops").iterdir()), "repeat must not create operations")

    def test_occupied_alias_blocks_without_overwrite(self):
        (self.media / "snes/3dboxes").mkdir()
        (self.media / "snes/3dboxes/keep.png").write_bytes(b"x")
        code, result = self.run_main("media", "esde", "aliases", "ensure")
        self.assertEqual(code, 3)
        self.assertEqual(result["status"], "blocked")
        self.assertTrue((self.media / "snes/3dboxes/keep.png").is_file())

    def test_rollback_removes_only_own_links_and_refuses_changed_link(self):
        code, plan = self.run_main("media", "esde", "aliases", "plan")
        opid = plan["operation_id"]
        self.run_main("media", "esde", "aliases", "apply", "--operation-id", opid, "--apply")
        code, rolled = self.run_main("media", "esde", "aliases", "rollback", "--operation-id", opid, "--rollback")
        self.assertEqual(rolled["status"], "rolled_back")
        self.assertFalse(os.path.lexists(self.media / "snes/3dboxes"))
        self.assertTrue((self.media / "snes/box").is_dir())
        code, plan = self.run_main("media", "esde", "aliases", "plan")
        self.run_main("media", "esde", "aliases", "apply", "--operation-id", plan["operation_id"], "--apply")
        (self.media / "snes/3dboxes").unlink(); os.symlink("../snes/box", self.media / "snes/3dboxes")
        code, _ = self.run_main("media", "esde", "aliases", "rollback", "--operation-id", plan["operation_id"], "--rollback")
        self.assertEqual(code, 2)
        self.assertTrue(os.path.islink(self.media / "snes/3dboxes"))

    def test_relative_aliases_survive_root_relocation(self):
        self.run_main("media", "esde", "aliases", "ensure")
        moved = Path(self.tmp.name + "-moved")
        os.rename(self.root, moved)
        self.addCleanup(lambda: os.rename(moved, self.root) if moved.exists() else None)
        self.assertEqual((moved / "media/snes/3dboxes").resolve(), (moved / "media/snes/box").resolve())


    def interrupted_creation(self):
        _, plan = self.run_main("media", "esde", "aliases", "plan")
        original = os.symlink
        def interrupted(target, alias, **kwargs):
            original(target, alias, **kwargs)
            raise SystemExit("power cut after link")
        with patch.object(esde_media.os, "symlink", side_effect=interrupted):
            with self.assertRaises(SystemExit):
                self.run_main("media", "esde", "aliases", "apply", "--operation-id", plan["operation_id"], "--apply")
        return plan["operation_id"]

    def test_apply_resumes_link_created_before_checkpoint(self):
        opid = self.interrupted_creation()
        manifest = json.loads((romtool.operation_dir(opid) / "manifest.json").read_text())
        self.assertEqual(manifest["status"], "applying")
        self.assertTrue(manifest["items"][0]["creation_intent"])
        code, result = self.run_main("media", "esde", "aliases", "apply", "--operation-id", opid, "--apply")
        self.assertEqual((code, result["status"]), (0, "verified"))

    def test_verify_requires_the_creation_checkpoint(self):
        opid = self.interrupted_creation()
        code, result = self.run_main("media", "esde", "aliases", "verify", "--operation-id", opid)
        self.assertEqual((code, result["status"]), (3, "failed"))
        self.assertIn("snes/3dboxes", result["failed"])

    def test_matching_foreign_link_without_intent_is_preserved(self):
        _, plan = self.run_main("media", "esde", "aliases", "plan")
        os.symlink("box", self.media / "snes/3dboxes")
        code, _ = self.run_main("media", "esde", "aliases", "apply", "--operation-id", plan["operation_id"], "--apply")
        self.assertEqual(code, 2)
        self.assertEqual(os.readlink(self.media / "snes/3dboxes"), "box")

    def test_directory_sync_failure_resumes_from_creation_intent(self):
        _, plan = self.run_main("media", "esde", "aliases", "plan")
        with patch.object(esde_media, "_sync_alias_directory", side_effect=OSError("fsync failed")):
            code, _ = self.run_main("media", "esde", "aliases", "apply", "--operation-id", plan["operation_id"], "--apply")
        self.assertEqual(code, 2)
        code, result = self.run_main("media", "esde", "aliases", "apply", "--operation-id", plan["operation_id"], "--apply")
        self.assertEqual((code, result["status"]), (0, "verified"))

    def test_rollback_handles_creation_before_checkpoint(self):
        opid = self.interrupted_creation()
        code, result = self.run_main("media", "esde", "aliases", "rollback", "--operation-id", opid, "--rollback")
        self.assertEqual((code, result["status"]), (0, "rolled_back"))
        self.assertFalse(os.path.lexists(self.media / "snes/3dboxes"))

    def test_rollback_resumes_after_unlink_before_checkpoint(self):
        _, plan = self.run_main("media", "esde", "aliases", "plan")
        opid = plan["operation_id"]
        self.run_main("media", "esde", "aliases", "apply", "--operation-id", opid, "--apply")
        original = Path.unlink
        alias = self.media / "snes/3dboxes"
        def interrupted(path, *args, **kwargs):
            original(path, *args, **kwargs)
            if path == alias:
                raise SystemExit("power cut after unlink")
        with patch.object(Path, "unlink", interrupted):
            with self.assertRaises(SystemExit):
                self.run_main("media", "esde", "aliases", "rollback", "--operation-id", opid, "--rollback")
        code, result = self.run_main("media", "esde", "aliases", "rollback", "--operation-id", opid, "--rollback")
        self.assertEqual((code, result["status"]), (0, "rolled_back"))
        self.assertFalse(os.path.lexists(alias))


if __name__ == "__main__":
    unittest.main()
