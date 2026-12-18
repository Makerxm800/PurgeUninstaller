"""Unit tests for Purge core logic. Run: python -m unittest discover -s tests

These run on Linux and Windows: demo mode stubs the Windows-only APIs, and
nothing here uninstalls or deletes anything real.
"""
import os
import sys
import tempfile
import unittest

os.environ["PURGE_DEMO"] = "1"
os.environ["PURGE_DATA_DIR"] = tempfile.mkdtemp(prefix="purge-test-")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import purge  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")


class TestHelpers(unittest.TestCase):
    def test_clean_name(self):
        self.assertEqual(purge.clean_name("Example App (64-bit) v2.1.0"), "Example App")
        self.assertEqual(purge.clean_name("Photo Editor x64"), "Photo Editor")

    def test_parse_date(self):
        self.assertEqual(purge.parse_date("20261218").year, 2026)
        self.assertIsNone(purge.parse_date("not a date"))
        self.assertIsNone(purge.parse_date(""))

    def test_within(self):
        self.assertTrue(purge._within(r"c:\program files\app\file.exe", r"c:\program files\app"))
        self.assertTrue(purge._within(r"c:\program files\app", r"c:\program files\app"))
        self.assertFalse(purge._within(r"c:\program files\apple", r"c:\program files\app"))


class TestBuildCmd(unittest.TestCase):
    def app(self, uninstall, quiet=""):
        return dict(uninstall=uninstall, quiet=quiet)

    def test_msi_becomes_uninstall(self):
        guid = "{12345678-1234-1234-1234-1234567890AB}"
        cmd = purge.build_cmd(self.app(f"MsiExec.exe /I{guid}"), quiet=False)
        self.assertIn("/X", cmd)
        quiet = purge.build_cmd(self.app(f"MsiExec.exe /I{guid}"), quiet=True)
        self.assertEqual(quiet, f"msiexec /x {guid} /qn /norestart")

    def test_inno_quiet_switches(self):
        cmd = purge.build_cmd(self.app(r'"C:\Program Files\App\unins000.exe"'), quiet=True)
        self.assertIn("/VERYSILENT", cmd)

    def test_quiet_string_preferred(self):
        cmd = purge.build_cmd(self.app("setup.exe /uninstall", "setup.exe /S"), quiet=True)
        self.assertEqual(cmd, "setup.exe /S")

    def test_no_quiet_available(self):
        self.assertIsNone(purge.build_cmd(self.app(r"C:\App\uninstall.exe"), quiet=True))

    def test_broken_entry_no_uninstaller(self):
        # Empty uninstall string falls back to the quiet one, never invents a command.
        self.assertEqual(purge.build_cmd(self.app("", "q.exe /S"), quiet=False), "q.exe /S")


class TestSafety(unittest.TestCase):
    def test_reg_key_blocks_system_areas(self):
        self.assertFalse(purge.reg_key_ok(dict(hive="HKLM", view=64, path=r"Software\Microsoft\Windows")))
        self.assertFalse(purge.reg_key_ok(dict(hive="HKLM", view=64, path=r"Software\Classes\CLSID")))
        self.assertFalse(purge.reg_key_ok(dict(hive="HKXX", view=64, path=r"Software\ExampleApp")))
        self.assertTrue(purge.reg_key_ok(dict(hive="HKCU", view=64, path=r"Software\ExampleSoftworks\PhotoEditor")))

    def test_safe_folder_rejects_shallow_and_missing(self):
        self.assertFalse(purge.safe_folder("/"))
        self.assertFalse(purge.safe_folder("/definitely/not/here/at/all"))

    def test_settings_safe_defaults(self):
        s = purge.settings()
        self.assertFalse(s["always_admin"])   # no admin demand at launch
        self.assertFalse(s["autoclean"])      # leftovers reviewed by default
        self.assertFalse(s["update_auto"])    # update check is manual by default
        self.assertTrue(s["confirm"])         # uninstall wizard shown first


class TestVersionAndUpdates(unittest.TestCase):
    def test_version_is_2(self):
        self.assertEqual(purge.VERSION, "2.0.0")

    def test_update_available(self):
        r = purge.check_update(fetch=lambda u: {"tag_name": "v2.1.0", "html_url": "https://example.invalid/r"})
        self.assertTrue(r["ok"] and r["update"] and r["latest"] == "2.1.0")

    def test_no_update(self):
        r = purge.check_update(fetch=lambda u: {"tag_name": "v1.0.0", "html_url": "x"})
        self.assertTrue(r["ok"] and not r["update"])

    def test_update_check_failure_is_honest(self):
        def boom(u):
            raise OSError("offline")
        r = purge.check_update(fetch=boom)
        self.assertFalse(r["ok"])


class TestDemoMode(unittest.TestCase):
    def test_demo_apps_are_sample_only(self):
        apps = purge.demo_apps()
        self.assertTrue(apps)
        self.assertTrue(all(a["name"].startswith(("Example", "Old", "Chat", "Purge")) for a in apps))

    def test_demo_scan_risky_unchecked(self):
        items = purge.demo_scan_items()
        risky = [i for i in items if i["warn"]]
        self.assertTrue(risky and all(not i["checked"] for i in risky))

    def test_demo_destructive_endpoints_blocked(self):
        for path in ("/api/restore", "/api/remove_entry", "/api/reg/clean",
                     "/api/startup_del", "/api/updates/remove", "/api/relaunch_admin"):
            self.assertIn(path, purge._DESTRUCTIVE)

    def test_demo_uninstall_is_simulated(self):
        purge.demo_apps()
        aid = next(iter(purge.APPS))
        job = purge.api_uninstall({}, {"id": aid})["job"]
        self.assertTrue(purge.JOBS[job]["removed"])
        self.assertIn("Demo", purge.JOBS[job]["msg"])


class TestPackaging(unittest.TestCase):
    def read(self, *parts):
        with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
            return f.read()

    def test_no_onefile_build(self):
        self.assertFalse(os.path.exists(os.path.join(ROOT, "Purge-onefile.spec")))

    def test_no_admin_manifest(self):
        self.assertIn("uac_admin=False", self.read("Purge.spec"))

    def test_installer_is_real(self):
        iss = self.read("installer", "Purge.iss")
        self.assertIn("PrivilegesRequired=lowest", iss)
        self.assertIn(r"DefaultDirName={autopf}\Purge", iss)
        self.assertIn("UninstallDisplayIcon", iss)
        self.assertIn("desktopicon", iss)
        self.assertIn("2.0.0", iss)

    def test_icon_assets_exist(self):
        for name in ("purge.svg", "purge.ico", "purge-256.png", "purge-512.png"):
            self.assertTrue(os.path.exists(os.path.join(ROOT, "assets", name)), name)


if __name__ == "__main__":
    unittest.main()


class TestServicesAndJunk(unittest.TestCase):
    def test_critical_service_protected(self):
        r = purge.api_service_action({}, {"name": "Spooler", "action": "delete"})
        self.assertFalse(r["ok"])
        r = purge.api_service_action({}, {"name": "RpcSs", "action": "stop"})
        self.assertFalse(r["ok"])

    def test_service_action_validation(self):
        self.assertFalse(purge.api_service_action({}, {"name": "x; rm", "action": "delete"})["ok"])
        self.assertFalse(purge.api_service_action({}, {"name": "Foo", "action": "explode"})["ok"])

    def test_demo_services_marked(self):
        items = purge.api_services({}, {})["items"]
        self.assertTrue(any(i["critical"] for i in items))
        self.assertTrue(any(not i["critical"] for i in items))

    def test_junk_path_guard(self):
        self.assertFalse(purge.junk_path_ok(r"C:\Windows\System32\kernel32.dll"))
        self.assertFalse(purge.junk_path_ok(r"C:\Program Files\Example\app.exe"))
        self.assertFalse(purge.junk_path_ok("/etc/passwd"))

    def test_demo_junk_scan_risky_unchecked(self):
        job = purge.api_junk_scan({}, {})["job"]
        items = purge.JOBS[job]["items"]
        self.assertTrue(items)
        self.assertTrue(all(not i["checked"] for i in items if i["warn"]))
