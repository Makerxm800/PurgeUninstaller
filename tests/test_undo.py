"""Undo list tests: remove a seeded footprint, undo it, and everything
backed up must come back with content intact. Can't-undo items are labelled,
clearing backups removes restore ability, and restore conflicts never
overwrite silently. Temp fixtures only."""
import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ["PURGE_DEMO"] = "1"
os.environ.setdefault("PURGE_DATA_DIR", tempfile.mkdtemp(prefix="purge-test-"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import purge  # noqa: E402
from test_deep_scan import DeepScanBase  # noqa: E402


class TestUndoEverything(DeepScanBase):
    def apply_ticked(self, mode):
        j = self.scan(mode)
        ticked = [i["id"] for i in j["items"] if i["checked"]]
        with mock.patch.object(purge.subprocess, "run",
                               return_value=mock.Mock(returncode=0, stdout=b"")), \
                mock.patch.object(purge, "proc_path",
                                  return_value=r"C:\Program Files\PhotoStudio\PhotoHelper.exe"):
            purge.adv_apply_job("apply-" + mode, j["plan"], ticked)
        return purge.JOBS["apply-" + mode]

    def test_remove_everything_then_undo_restores(self):
        res = self.apply_ticked("everything")
        self.assertEqual(res["failed"], 0, res["log"])
        self.assertFalse(os.path.exists(self.install))
        self.assertFalse(self.reg.exists("HKCU", 64, r"Software\NovaSoft\PhotoStudio"))
        undo = purge.api_undo({}, {})
        self.assertTrue(undo["items"], "removal must appear in the Undo list")
        sess = undo["items"][0]
        self.assertEqual(sess["tool"], "Remove everything")
        self.assertGreater(sess["undoable"], 5)
        # process item is honestly labelled can't-undo
        cant = [i for i in sess["items"] if not i["undoable"]]
        self.assertTrue(any("stopped" in i["reason"] for i in cant), cant)
        with mock.patch.object(purge.subprocess, "run",
                               return_value=mock.Mock(returncode=0, stdout=b"")):
            out = purge.api_undo_restore({}, {"id": sess["id"]})
        self.assertTrue(out["ok"], out)
        # files back, content intact
        self.assertTrue(os.path.isdir(self.install))
        with open(os.path.join(self.install, "PhotoStudio.exe"), "rb") as fh:
            self.assertEqual(fh.read(), b"x" * 2048)
        for p in self.leftovers:
            self.assertTrue(os.path.isdir(p), p)
        self.assertTrue(os.path.isfile(self.loose))
        # registry + startup back
        self.assertTrue(self.reg.exists("HKCU", 64, r"Software\NovaSoft\PhotoStudio"))
        self.assertEqual(self.reg.value("HKCU", 64, r"Software\NovaSoft\PhotoStudio", "License"), "x")
        self.assertTrue(self.reg.exists("HKLM", 64, r"SOFTWARE\Classes\PhotoStudio.Image"))
        self.assertIsNotNone(self.reg.value(
            "HKCU", 64, r"Software\Microsoft\Windows\CurrentVersion\Run", "PhotoStudioTray"))
        # status updated
        sess2 = purge.api_undo({}, {})["items"][0]
        self.assertEqual(sess2["status"], "restored")

    def test_files_only_then_undo(self):
        self.apply_ticked("files")
        self.assertFalse(os.path.exists(self.install))
        self.assertTrue(self.reg.exists("HKCU", 64, r"Software\NovaSoft\PhotoStudio"),
                        "files-only must not touch registry")
        sess = purge.api_undo({}, {})["items"][0]
        self.assertEqual(sess["tool"], "Files & folders only")
        out = purge.api_undo_restore({}, {"id": sess["id"]})
        self.assertTrue(out["ok"], out)
        self.assertTrue(os.path.isdir(self.install))
        for p in self.leftovers:
            self.assertTrue(os.path.isdir(p), p)


class TestUndoSafety(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="purge-undo-")

    def test_shortcut_backup_and_conflict(self):
        lnk = os.path.join(self.tmp, "PhotoStudio.lnk")
        with open(lnk, "wb") as fh:
            fh.write(b"shortcut-bytes")
        sess = purge._new_undo_session("PhotoStudio", "Remove everything", "everything")
        rec, moved = purge._backup_item(sess, dict(kind="path", path=lnk, label="Delete shortcut",
                                                   detail=lnk, group="Shortcuts"))
        self.assertTrue(moved and rec["undoable"])
        self.assertFalse(os.path.exists(lnk))
        # something new appears at the original place: restore must not overwrite it
        with open(lnk, "wb") as fh:
            fh.write(b"new-file")
        ok, note = purge._restore_item(rec)
        self.assertTrue(ok, note)
        with open(lnk, "rb") as fh:
            self.assertEqual(fh.read(), b"new-file")
        restored = lnk + " (restored by Purge)"
        with open(restored, "rb") as fh:
            self.assertEqual(fh.read(), b"shortcut-bytes")

    def test_over_cap_labelled_cant_undo(self):
        big = os.path.join(self.tmp, "big.bin")
        with open(big, "wb") as fh:
            fh.write(b"x" * 4096)
        sess = purge._new_undo_session("Big", "Junk Cleaner")
        with mock.patch.object(purge, "UNDO_CAP", 1024):
            rec, moved = purge._backup_item(sess, dict(kind="path", path=big, label="Big",
                                                       detail=big, group="Files & folders"))
        self.assertFalse(moved)
        self.assertFalse(rec["undoable"])
        self.assertIn("Too large", rec["reason"])
        self.assertTrue(os.path.exists(big), "over-cap item is left for the normal delete path")

    def test_clear_backups_removes_restore_ability(self):
        f = os.path.join(self.tmp, "keep.txt")
        with open(f, "w") as fh:
            fh.write("data")
        sess = purge._new_undo_session("Keep", "Junk Cleaner")
        rec, moved = purge._backup_item(sess, dict(kind="path", path=f, label="keep.txt",
                                                   detail=f, group="Files & folders"))
        self.assertTrue(moved)
        sess["items"].append(rec)
        purge._save_undo_session(sess)
        out = purge.api_undo_clear({}, {"id": sess["id"]})
        self.assertTrue(out["ok"])
        listed = next(s for s in purge.api_undo({}, {})["items"] if s["id"] == sess["id"])
        self.assertEqual(listed["status"], "cleared")
        self.assertTrue(all(not i["undoable"] and i["reason"] == "Backup cleared"
                            for i in listed["items"]))
        res = purge.api_undo_restore({}, {"id": sess["id"]})
        self.assertEqual(res["restored"], 0)
        self.assertFalse(os.path.exists(f))


if __name__ == "__main__":
    unittest.main()
