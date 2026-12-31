"""Deep leftover-removal tests: a seeded fake program footprint must be
found in EVERY category and removed by "Remove everything", while
"Files & folders only" must leave registry/services/tasks/etc untouched,
and protected/shared entries must never be removed.

Run: python -m unittest discover -s tests -v
Everything is seeded in temp folders + a fake in-memory registry.
Nothing real on this machine is touched.
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ["PURGE_DEMO"] = "1"
os.environ["PURGE_DATA_DIR"] = tempfile.mkdtemp(prefix="purge-test-")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import purge  # noqa: E402


# ---------------------------------------------------------------- fake winreg
class FakeKey:
    def __init__(self, reg, root, view, path):
        self.reg, self.root, self.view, self.path = reg, root, view, path

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeWinReg:
    """Just enough winreg for the scan/apply code, backed by nested dicts.
    Tree node: {"_values": {name: (value, type)}, "<SubKey>": {...}}"""
    HKEY_LOCAL_MACHINE = "HKLM"
    HKEY_CURRENT_USER = "HKCU"
    HKEY_CLASSES_ROOT = "HKCR"
    KEY_READ = 0x1
    KEY_WRITE = 0x2
    KEY_SET_VALUE = 0x4
    KEY_ALL_ACCESS = 0x8
    KEY_WOW64_64KEY = 0x100
    KEY_WOW64_32KEY = 0x200
    REG_SZ = REG_EXPAND_SZ = REG_DWORD = REG_BINARY = REG_MULTI_SZ = 1

    def __init__(self):
        self.trees = {}  # (root, view) -> node

    def _view(self, acc):
        return 32 if acc & self.KEY_WOW64_32KEY else 64

    def _node(self, root, view, path, create=False):
        node = self.trees.setdefault((root, view), {"_values": {}})
        for seg in [s for s in str(path).split("\\") if s]:
            nxt = None
            for k in node:
                if k != "_values" and k.lower() == seg.lower():
                    nxt = node[k]
                    break
            if nxt is None:
                if not create:
                    raise OSError(f"no key {path}")
                nxt = {"_values": {}}
                node[seg] = nxt
            node = nxt
        return node

    def seed(self, root, view, path, values=None):
        node = self._node(root, view, path, create=True)
        for name, val in (values or {}).items():
            node["_values"][name] = (val, 1)
        return node

    def exists(self, root, view, path):
        try:
            self._node(root, view, path)
            return True
        except OSError:
            return False

    def value(self, root, view, path, name):
        try:
            return self._node(root, view, path)["_values"][name][0]
        except (OSError, KeyError):
            return None

    # winreg surface used by purge.py
    def OpenKey(self, key, sub, reserved=0, access=0):
        if isinstance(key, FakeKey):
            root, view = key.root, self._view(access) if access & 0x300 else key.view
            path = (key.path + "\\" + sub) if sub else key.path
        else:
            root, view, path = key, self._view(access), sub or ""
        self._node(root, view, path)  # raises if missing
        return FakeKey(self, root, view, path)

    def CloseKey(self, key):
        pass

    def EnumKey(self, key, i):
        subs = [k for k in self._node(key.root, key.view, key.path) if k != "_values"]
        if i >= len(subs):
            raise OSError("no more keys")
        return subs[i]

    def EnumValue(self, key, i):
        vals = list(self._node(key.root, key.view, key.path)["_values"].items())
        if i >= len(vals):
            raise OSError("no more values")
        name, (val, typ) = vals[i]
        return name, val, typ

    def QueryValueEx(self, key, name):
        vals = self._node(key.root, key.view, key.path)["_values"]
        for k, v in vals.items():
            if k.lower() == str(name).lower():
                return v
        raise OSError("no value")

    def CreateKeyEx(self, root, path, reserved=0, access=0):
        view = self._view(access)
        self._node(root, view, path, create=True)
        return FakeKey(self, root, view, path)

    def SetValueEx(self, key, name, reserved, typ, val):
        self._node(key.root, key.view, key.path, create=True)["_values"][name] = (val, typ)

    def DeleteValue(self, key, name):
        vals = self._node(key.root, key.view, key.path)["_values"]
        for k in list(vals):
            if k.lower() == str(name).lower():
                del vals[k]
                return
        raise OSError("no value")

    def DeleteKeyEx(self, root, path, access, reserved=0):
        view = self._view(access)
        parent, _, leaf = str(path).rpartition("\\")
        node = self._node(root, view, parent)
        for k in list(node):
            if k != "_values" and k.lower() == leaf.lower():
                if [x for x in node[k] if x != "_values"]:
                    raise OSError("key has subkeys")
                del node[k]
                return
        raise OSError("no key")

    def __getattr__(self, name):
        def _raise(*a, **k):
            raise OSError(f"fake registry: {name} not implemented")
        return _raise


# ---------------------------------------------------------------- seeded footprint
class DeepScanBase(unittest.TestCase):
    """Seeds one fake program, PhotoStudio by NovaSoft, everywhere a real
    program leaves traces, plus protected/shared neighbours."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="purge-deep-")
        self.reg = FakeWinReg()
        self._saved = (purge.wr, purge.HROOT, purge.HIVES, purge.VIEWS, purge.RUN_KEYS, purge.DEMO)
        purge.DEMO = False  # exercise the real scan/apply/undo paths, not demo simulation
        purge.wr = self.reg
        purge.HROOT = {"HKLM": "HKLM", "HKCU": "HKCU"}
        purge.HIVES = {"HKCU": "HKCU", "HKLM": "HKLM"}
        purge.VIEWS = {64: FakeWinReg.KEY_WOW64_64KEY, 32: FakeWinReg.KEY_WOW64_32KEY}
        purge.RUN_KEYS = [("HKCU", "HKCU", FakeWinReg.KEY_WOW64_64KEY, "Current user"),
                          ("HKLM", "HKLM", FakeWinReg.KEY_WOW64_64KEY, "All users"),
                          ("HKLM", "HKLM", FakeWinReg.KEY_WOW64_32KEY, "All users (32-bit)")]
        self.addCleanup(self._restore)
        self.seed_files()
        self.seed_registry()

    def _restore(self):
        purge.wr, purge.HROOT, purge.HIVES, purge.VIEWS, purge.RUN_KEYS, purge.DEMO = self._saved

    def mkdir(self, *parts, files=("data.bin",)):
        path = os.path.join(self.tmp, *parts)
        os.makedirs(path, exist_ok=True)
        for f in files:
            with open(os.path.join(path, f), "wb") as fh:
                fh.write(b"x" * 2048)
        return path

    def seed_files(self):
        t = self.tmp
        # install folder (the picked file lives here)
        self.install = self.mkdir("Program Files", "PhotoStudio",
                                  files=("PhotoStudio.exe", "PhotoHelper.exe", "core.dll"))
        self.exe = os.path.join(self.install, "PhotoStudio.exe")
        # leftover folders in every standard root, under variant names
        self.leftovers = [
            self.mkdir("AppData", "Roaming", "NovaSoft", "PhotoStudio"),
            self.mkdir("AppData", "Local", "PhotoStudioUpdater"),
            self.mkdir("AppData", "Local", "Programs", "PhotoStudio"),
            self.mkdir("ProgramData", "NovaSoft", "PhotoStudio"),
            self.mkdir("Program Files (x86)", "PhotoStudio"),
            self.mkdir("Common Files", "NovaSoft", "PhotoStudio"),
            self.mkdir("Start Menu", "Programs", "PhotoStudio"),
            self.mkdir("Temp", "PhotoStudioSetup"),
        ]
        self.loose = os.path.join(t, "Temp", "photostudio.log")
        with open(self.loose, "wb") as fh:
            fh.write(b"log")
        # neighbours that must survive: another app, a shared folder, and a
        # same-named folder inside a shared (Microsoft) tree = Review only.
        self.other_app = self.mkdir("Program Files", "OtherApp", files=("OtherApp.exe",))
        self.shared = self.mkdir("Common Files", "SharedCodecs")
        self.shared_named = self.mkdir("AppData", "Local", "Microsoft", "PhotoStudio")
        self.roots = [
            (os.path.join(t, "Program Files"), "plain"),
            (os.path.join(t, "Program Files (x86)"), "plain"),
            (os.path.join(t, "Common Files"), "plain"),
            (os.path.join(t, "AppData", "Roaming"), "data"),
            (os.path.join(t, "AppData", "Local"), "data"),
            (os.path.join(t, "ProgramData"), "data"),
            (os.path.join(t, "Start Menu", "Programs"), "data"),
            (os.path.join(t, "Temp"), "temp"),
        ]

    def seed_registry(self):
        r = self.reg
        exe = r"C:\Program Files\PhotoStudio\PhotoStudio.exe"
        upd = r"C:\Users\you\AppData\Local\PhotoStudioUpdater\updater.exe"
        # software keys: publisher\product, product, 32-bit view
        r.seed("HKCU", 64, r"Software\NovaSoft\PhotoStudio", {"License": "x"})
        r.seed("HKLM", 64, r"SOFTWARE\PhotoStudio", {"InstallDir": r"C:\Program Files\PhotoStudio"})
        r.seed("HKLM", 32, r"SOFTWARE\NovaSoft\PhotoStudio", {"License": "x"})
        r.seed("HKCU", 64, r"Software\OtherVendor\OtherApp", {"License": "keep"})
        r.seed("HKCU", 64, r"Software\Microsoft\Windows\CurrentVersion", {"Keep": "1"})
        # broken installed-programs entry
        r.seed("HKLM", 64, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\PhotoStudio_is1",
               {"DisplayName": "PhotoStudio", "Publisher": "NovaSoft",
                "InstallLocation": r"C:\Program Files\PhotoStudio",
                "UninstallString": r'"C:\Program Files\PhotoStudio\unins000.exe"'})
        r.seed("HKLM", 64, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\OtherApp",
               {"DisplayName": "OtherApp", "Publisher": "OtherVendor"})
        # file association ProgID + open-with entries
        r.seed("HKLM", 64, r"SOFTWARE\Classes\PhotoStudio.Image\shell\open\command",
               {"": f'"{exe}" "%1"'})
        r.seed("HKLM", 64, r"SOFTWARE\Classes\.jpg\OpenWithProgids", {"PhotoStudio.Image": ""})
        r.seed("HKCU", 64, r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.jpg\OpenWithList",
               {"a": "PhotoStudio.exe", "b": "OtherApp.exe"})
        r.seed("HKLM", 64, r"SOFTWARE\Classes\OtherApp.Image\shell\open\command",
               {"": r'"C:\Program Files\OtherApp\OtherApp.exe" "%1"'})
        # app paths + applications registration
        r.seed("HKLM", 64, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\PhotoStudio.exe",
               {"": exe})
        r.seed("HKCU", 64, r"Software\Classes\Applications\PhotoStudio.exe\shell\open\command",
               {"": f'"{exe}" "%1"'})
        # context menu verb + handler
        r.seed("HKLM", 64, r"SOFTWARE\Classes\*\shell\Open with PhotoStudio\command",
               {"": f'"{exe}" "%1"'})
        r.seed("HKCU", 64, r"Software\Classes\SystemFileAssociations\image\shell\Edit with PhotoStudio\command",
               {"": f'"{exe}" "%1"'})
        # startup Run entry (points at the AppData updater, not the install folder)
        r.seed("HKCU", 64, r"Software\Microsoft\Windows\CurrentVersion\Run",
               {"PhotoStudioTray": f'"{upd}" --background', "OtherTray": r"C:\Other\other.exe"})
        # services: product helper in AppData, a critical service that merely
        # mentions the name, and an unrelated service
        r.seed("HKLM", 64, r"SYSTEM\CurrentControlSet\Services\PhotoStudioHelper",
               {"ImagePath": upd, "DisplayName": "PhotoStudio Helper", "Type": 16})
        r.seed("HKLM", 64, r"SYSTEM\CurrentControlSet\Services\Spooler",
               {"ImagePath": r"C:\Windows\System32\spoolsv.exe",
                "DisplayName": "Print Spooler", "Description": "Prints PhotoStudio files", "Type": 16})
        r.seed("HKLM", 64, r"SYSTEM\CurrentControlSet\Services\OtherSvc",
               {"ImagePath": r"C:\Program Files\OtherApp\svc.exe", "DisplayName": "Other Service", "Type": 16})
        # MUI cache record
        r.seed("HKCU", 64, r"Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\MuiCache",
               {exe: "PhotoStudio", r"C:\Program Files\OtherApp\OtherApp.exe": "OtherApp"})

    def ctx(self):
        upd = r"C:\Users\you\AppData\Local\PhotoStudioUpdater\updater.exe"
        return {
            "apps": [],
            "roots": self.roots,
            "procs": lambda: [{"ProcessId": 4242, "ExecutablePath": r"C:\Program Files\PhotoStudio\PhotoHelper.exe"}],
            "tasks": lambda: [
                {"p": "\\NovaSoft\\", "n": "PhotoStudio Update", "a": upd + " /check"},
                {"p": "\\Microsoft\\Windows\\", "n": "PhotoStudio Cleanup", "a": upd},
                {"p": "\\", "n": "OtherTask", "a": r"C:\Program Files\OtherApp\other.exe"},
            ],
            "lnks": lambda: [
                {"p": r"C:\Users\you\Desktop\PhotoStudio.lnk",
                 "t": r"C:\Program Files\PhotoStudio\PhotoStudio.exe"},
                {"p": r"C:\Users\you\AppData\Roaming\Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar\PhotoStudio.lnk",
                 "t": ""},
                {"p": r"C:\Users\you\Desktop\OtherApp.lnk",
                 "t": r"C:\Program Files\OtherApp\OtherApp.exe"},
            ],
            "drivers": lambda: [],
            "fw": lambda: [
                {"id": "fw-photo", "p": r"C:\Program Files\PhotoStudio\PhotoStudio.exe", "d": "PhotoStudio"},
                {"id": "fw-other", "p": r"C:\Program Files\OtherApp\OtherApp.exe", "d": "OtherApp"},
            ],
        }

    def anchor(self):
        return dict(name="PhotoStudio", publisher="NovaSoft", folder=self.install,
                    exe=self.exe, stem="PhotoStudio", picked_file=True, dedicated=True)

    def scan(self, mode="everything"):
        job = "test-" + mode
        purge.adv_scan_job(job, [self.anchor()], [], remove_mode=mode, ctx_override=self.ctx())
        return purge.JOBS[job]


class TestRemoveEverything(DeepScanBase):
    def test_scan_finds_every_category(self):
        j = self.scan("everything")
        groups = {i["group"] for i in j["items"]}
        for g in ("Files & folders", "Shortcuts", "Startup items", "Scheduled tasks",
                  "Services", "Firewall rules", "Context menu", "Registry keys",
                  "Registry values", "Running processes", "Installed programs"):
            self.assertIn(g, groups, f"missing category {g}: {sorted(groups)}")
        details = " | ".join(i["detail"] for i in j["items"])
        for p in self.leftovers:
            self.assertIn(p, details, f"leftover folder not found: {p}")
        self.assertIn(self.loose, details)
        # neighbours are not offered as ticked items
        ticked = [i for i in j["items"] if i["checked"]]
        self.assertFalse(any(self.other_app in i["detail"] for i in ticked))
        self.assertFalse(any(self.shared in i["detail"] for i in ticked))
        self.assertFalse(any("Spooler" in i["label"] for i in j["items"]),
                         "critical service must never be offered")
        self.assertFalse(any("Microsoft" in i["label"] and "task" in i["label"].lower()
                             for i in j["items"]), "Microsoft task must not be offered")
        # same-named folder inside Microsoft tree: offered only as Review
        shared_items = [i for i in j["items"] if self.shared_named in i["detail"]]
        self.assertTrue(shared_items and all(not i["checked"] and i["warn"] for i in shared_items))

    def test_apply_removes_everything_ticked_and_keeps_protected(self):
        j = self.scan("everything")
        plan = purge.ADV[j["plan"]]
        ticked_ids = [i["id"] for i in j["items"] if i["checked"]]
        with mock.patch.object(purge.subprocess, "run",
                               return_value=mock.Mock(returncode=0)) as run, \
                mock.patch.object(purge, "proc_path",
                                  return_value=r"C:\Program Files\PhotoStudio\PhotoHelper.exe"):
            purge.adv_apply_job("apply-all", j["plan"], ticked_ids)
        res = purge.JOBS["apply-all"]
        self.assertEqual(res["failed"], 0, res["log"])
        # files gone
        self.assertFalse(os.path.exists(self.install))
        for p in self.leftovers:
            self.assertFalse(os.path.exists(p), p)
        self.assertFalse(os.path.exists(self.loose))
        # neighbours survive
        self.assertTrue(os.path.isdir(self.other_app))
        self.assertTrue(os.path.isdir(self.shared))
        self.assertTrue(os.path.isdir(self.shared_named), "Review item must stay when unticked")
        # registry gone
        r = self.reg
        self.assertFalse(r.exists("HKCU", 64, r"Software\NovaSoft\PhotoStudio"))
        self.assertFalse(r.exists("HKLM", 64, r"SOFTWARE\PhotoStudio"))
        self.assertFalse(r.exists("HKLM", 32, r"SOFTWARE\NovaSoft\PhotoStudio"))
        self.assertFalse(r.exists("HKLM", 64,
                                  r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\PhotoStudio_is1"))
        self.assertFalse(r.exists("HKLM", 64, r"SOFTWARE\Classes\PhotoStudio.Image"))
        self.assertIsNone(r.value("HKLM", 64, r"SOFTWARE\Classes\.jpg\OpenWithProgids", "PhotoStudio.Image"))
        self.assertIsNone(r.value("HKCU", 64,
                                  r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.jpg\OpenWithList", "a"))
        self.assertEqual(r.value("HKCU", 64,
                                 r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.jpg\OpenWithList", "b"),
                         "OtherApp.exe")
        self.assertFalse(r.exists("HKLM", 64, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\PhotoStudio.exe"))
        self.assertFalse(r.exists("HKLM", 64, r"SOFTWARE\Classes\*\shell\Open with PhotoStudio"))
        self.assertIsNone(r.value("HKCU", 64, r"Software\Microsoft\Windows\CurrentVersion\Run", "PhotoStudioTray"))
        self.assertEqual(r.value("HKCU", 64, r"Software\Microsoft\Windows\CurrentVersion\Run", "OtherTray"),
                         r"C:\Other\other.exe")
        # protected / unrelated registry survives
        self.assertTrue(r.exists("HKCU", 64, r"Software\OtherVendor\OtherApp"))
        self.assertTrue(r.exists("HKCU", 64, r"Software\Microsoft\Windows\CurrentVersion"))
        self.assertTrue(r.exists("HKLM", 64, r"SOFTWARE\Classes\OtherApp.Image"))
        self.assertTrue(r.exists("HKLM", 64, r"SYSTEM\CurrentControlSet\Services\Spooler"))
        # service/task/firewall/process removal was actually attempted
        cmds = " ".join(" ".join(str(x) for x in c.args[0]) for c in run.call_args_list if c.args)
        self.assertIn("PhotoStudioHelper", cmds)
        self.assertIn("PhotoStudio Update", cmds)


class TestFilesOnly(DeepScanBase):
    def test_files_only_scan_and_apply(self):
        j = self.scan("files")
        self.assertTrue(j["items"])
        self.assertTrue(all(i["group"] == "Files & folders" for i in j["items"]),
                        [i["group"] for i in j["items"]])
        ticked_ids = [i["id"] for i in j["items"] if i["checked"]]
        with mock.patch.object(purge.subprocess, "run",
                               return_value=mock.Mock(returncode=0)):
            purge.adv_apply_job("apply-files", j["plan"], ticked_ids)
        self.assertFalse(os.path.exists(self.install))
        for p in self.leftovers:
            self.assertFalse(os.path.exists(p), p)
        # everything else is untouched
        r = self.reg
        self.assertTrue(r.exists("HKCU", 64, r"Software\NovaSoft\PhotoStudio"))
        self.assertTrue(r.exists("HKLM", 64, r"SOFTWARE\Classes\PhotoStudio.Image"))
        self.assertTrue(r.exists("HKLM", 64, r"SYSTEM\CurrentControlSet\Services\PhotoStudioHelper"))
        self.assertEqual(r.value("HKCU", 64, r"Software\Microsoft\Windows\CurrentVersion\Run",
                                 "PhotoStudioTray"),
                         r'"C:\Users\you\AppData\Local\PhotoStudioUpdater\updater.exe" --background')
        self.assertTrue(os.path.isdir(self.other_app))

    def test_files_mode_apply_refuses_non_file_ids(self):
        # Even if a plan is tampered with, files mode cannot apply registry items.
        j = self.scan("everything")
        purge.ADV[j["plan"]]["remove_mode"] = "files"
        reg_ids = [i["id"] for i in j["items"] if i["group"] == "Registry keys"]
        purge.adv_apply_job("apply-tamper", j["plan"], reg_ids)
        self.assertTrue(self.reg.exists("HKCU", 64, r"Software\NovaSoft\PhotoStudio"))


class TestMatching(unittest.TestCase):
    def test_name_variants(self):
        anc = dict(name="PhotoStudio", publisher="NovaSoft", folder=r"C:\Program Files\PhotoStudio",
                   exe=r"C:\Program Files\PhotoStudio\PhotoStudio.exe")
        cands = purge.anchor_cands(anc)
        self.assertEqual(purge._name_match("PhotoStudioUpdater", cands), 2)
        self.assertEqual(purge._name_match("NovaSoftPhotoStudio", cands), 2)
        self.assertEqual(purge._name_match("PhotoStudio 2024", cands), 2)
        self.assertEqual(purge._name_match("OtherApp", cands), 0)
        self.assertEqual(purge._name_match("Microsoft", cands), 0)

    def test_matcher_catches_appdata_updater(self):
        anc = dict(name="PhotoStudio", publisher="NovaSoft", folder=r"C:\Program Files\PhotoStudio",
                   exe=r"C:\Program Files\PhotoStudio\PhotoStudio.exe")
        M = purge.make_matcher(anc)
        self.assertTrue(M(r'"C:\Users\you\AppData\Local\PhotoStudioUpdater\updater.exe" --background'))
        self.assertTrue(M(r"C:\ProgramData\NovaSoft\PhotoStudio\helper.exe"))
        self.assertFalse(M(r"C:\Program Files\OtherApp\OtherApp.exe"))

    def test_anchor_from_app_keeps_exe(self):
        a = dict(name="PhotoStudio", publisher="NovaSoft", loc="",
                 icon=r"C:\Program Files\PhotoStudio\PhotoStudio.exe,0",
                 uninstall=r'"C:\Program Files\PhotoStudio\unins000.exe"')
        anc = purge.anchor_from_app(a)
        self.assertIn("photostudio.exe", anc["exe_names"])
        self.assertTrue(anc["folder"].endswith("PhotoStudio"))

    def test_reg_guards(self):
        ok = lambda p: purge.reg_key_ok(dict(hive="HKLM", view=64, path=p))
        self.assertTrue(ok(r"SOFTWARE\NovaSoft\PhotoStudio"))
        self.assertTrue(ok(r"SOFTWARE\Classes\PhotoStudio.Image"))
        self.assertTrue(ok(r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\PhotoStudio_is1"))
        self.assertFalse(ok(r"SOFTWARE\Microsoft\Windows"))
        self.assertFalse(ok(r"SOFTWARE\Classes\.jpg"))
        self.assertFalse(ok(r"SOFTWARE\Classes\exefile"))
        self.assertFalse(ok(r"SOFTWARE\Classes\CLSID\{1234}"))


if __name__ == "__main__":
    unittest.main()
