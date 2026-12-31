"""Silent-update tests. Run: python -m unittest discover -s tests

Everything is mocked: no real network download of an installer, no real
install, nothing closes. The GitHub payloads are shaped like the real API.
"""
import hashlib
import io
import os
import sys
import tempfile
import unittest

os.environ["PURGE_DEMO"] = "1"
os.environ["PURGE_DATA_DIR"] = tempfile.mkdtemp(prefix="purge-test-")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import purge  # noqa: E402

SETUP_BYTES = b"MZ" + b"\x90" * 4094
DIGEST = hashlib.sha256(SETUP_BYTES).hexdigest()


def asset(version="2.2.0", arch="x64", size=None, digest=DIGEST, url=None, name=None):
    name = name or f"Purge-Setup-{version}-{arch}.exe"
    return {"name": name,
            "browser_download_url": url or
            f"https://github.com/Makerxm800/PurgeUninstaller/releases/download/v{version}/{name}",
            "size": len(SETUP_BYTES) if size is None else size,
            "digest": f"sha256:{digest}" if digest else None}


def payload(version="2.2.0", assets=None, body="**What's new**\n- Quieter updates\n- Faster scan"):
    return {"tag_name": f"v{version}",
            "html_url": f"https://github.com/Makerxm800/PurgeUninstaller/releases/tag/v{version}",
            "body": body,
            "assets": assets if assets is not None else [asset(version, "x64"), asset(version, "x86")]}


def installed_info(**kw):
    info = dict(exe=r"C:\Users\you\AppData\Local\Programs\Purge\Purge.exe",
                dir=r"C:\Users\you\AppData\Local\Programs\Purge",
                installed=True, portable=False, all_users=False,
                default_dir=r"C:\Users\you\AppData\Local\Programs\Purge")
    info.update(kw)
    return info


class FakeResponse(io.BytesIO):
    def __init__(self, data, url="https://objects.githubusercontent.com/github-production-release-asset/x"):
        super().__init__(data)
        self._url = url

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class TestArchAndVersions(unittest.TestCase):
    def test_arch_matches_build(self):
        self.assertEqual(purge.update_arch(bits=64), "x64")
        # 32-bit Purge on 64-bit Windows keeps x86: in-place upgrade, same folder.
        self.assertEqual(purge.update_arch(bits=32), "x86")

    def test_version_compare(self):
        for latest, newer in (("2.2.0", True), ("2.1.0", False), ("2.0.9", False), ("3.0", True)):
            r = purge.check_update(fetch=lambda u, v=latest: payload(v, assets=[]),
                                   arch="x64", info=installed_info())
            self.assertEqual(r["update"], newer, latest)
            self.assertEqual(r["current"], "2.1.1")


class TestAssetSelection(unittest.TestCase):
    def test_picks_matching_arch(self):
        for arch in ("x64", "x86"):
            r = purge.check_update(fetch=lambda u: payload(), arch=arch, info=installed_info())
            self.assertTrue(r["ok"] and r["update"] and r["can_silent"])
            self.assertEqual(r["asset"]["name"], f"Purge-Setup-2.2.0-{arch}.exe")
            self.assertEqual(r["asset"]["size"], len(SETUP_BYTES))
            self.assertNotIn("url", r["asset"])  # download URL never handed to the UI
            self.assertIn("Quieter updates", r["notes"])

    def test_rejects_wrong_host(self):
        bad = [asset(url="https://evil.example.com/Makerxm800/PurgeUninstaller/releases/download/v2.2.0/Purge-Setup-2.2.0-x64.exe")]
        r = purge.check_update(fetch=lambda u: payload(assets=bad), arch="x64", info=installed_info())
        self.assertTrue(r["update"])
        self.assertFalse(r["can_silent"])
        self.assertIsNone(r["asset"])

    def test_rejects_wrong_repo_and_name(self):
        cases = [
            asset(url="https://github.com/SomeoneElse/PurgeUninstaller/releases/download/v2.2.0/Purge-Setup-2.2.0-x64.exe"),
            asset(name="Purge-Setup-2.2.0-x64.exe.backup"),
            asset(name="Setup.exe"),
            asset(version="2.1.0"),          # asset for a different version than the tag
            asset(size=0),
            asset(digest="not-a-digest"),
        ]
        for a in cases:
            self.assertIsNone(purge.validate_update_asset(a, "2.2.0", "x64"), a["name"])

    def test_http_rejected(self):
        a = asset(url="http://github.com/Makerxm800/PurgeUninstaller/releases/download/v2.2.0/Purge-Setup-2.2.0-x64.exe")
        self.assertIsNone(purge.validate_update_asset(a, "2.2.0", "x64"))


class TestDownload(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="purge-upd-")
        self.asset = purge.validate_update_asset(asset(), "2.2.0", "x64")

    def test_download_progress_and_verify(self):
        seen = []
        path = purge.download_update(self.asset, dest_dir=self.dir,
                                     progress=lambda g, t: seen.append((g, t)),
                                     opener=lambda url: FakeResponse(SETUP_BYTES))
        self.assertTrue(os.path.exists(path))
        self.assertEqual(seen[-1], (len(SETUP_BYTES), len(SETUP_BYTES)))
        self.assertFalse(os.path.exists(path + ".part"))
        # Second call reuses the verified copy without downloading again.
        again = purge.download_update(self.asset, dest_dir=self.dir,
                                      opener=lambda url: (_ for _ in ()).throw(AssertionError("no download")))
        self.assertEqual(again, path)

    def test_size_mismatch_aborts_and_cleans(self):
        with self.assertRaises(purge.UpdateError):
            purge.download_update(self.asset, dest_dir=self.dir,
                                  opener=lambda url: FakeResponse(SETUP_BYTES[:-10]))
        self.assertEqual(os.listdir(self.dir), [])

    def test_digest_mismatch_aborts_and_cleans(self):
        wrong = b"MZ" + b"\x91" * 4094  # same size, different bytes
        with self.assertRaises(purge.UpdateError):
            purge.download_update(self.asset, dest_dir=self.dir,
                                  opener=lambda url: FakeResponse(wrong))
        self.assertEqual(os.listdir(self.dir), [])

    def test_not_a_pe_aborts(self):
        no_digest = purge.validate_update_asset(asset(digest=""), "2.2.0", "x64")
        with self.assertRaises(purge.UpdateError):
            purge.download_update(no_digest, dest_dir=self.dir,
                                  opener=lambda url: FakeResponse(b"NO" + b"\x90" * 4094))
        self.assertEqual(os.listdir(self.dir), [])

    def test_cancel_cleans_partial(self):
        with self.assertRaises(purge.UpdateCancelled):
            purge.download_update(self.asset, dest_dir=self.dir, cancelled=lambda: True,
                                  opener=lambda url: FakeResponse(SETUP_BYTES))
        self.assertEqual(os.listdir(self.dir), [])

    def test_redirect_to_strange_host_aborts(self):
        with self.assertRaises(purge.UpdateError):
            purge.download_update(self.asset, dest_dir=self.dir,
                                  opener=lambda url: FakeResponse(SETUP_BYTES, "https://evil.example.com/x.exe"))
        self.assertEqual(os.listdir(self.dir), [])


class TestSilentInstall(unittest.TestCase):
    def test_exact_inno_flags(self):
        args = purge.silent_install_args(r"C:\Temp\Purge-Setup-2.2.0-x64.exe",
                                         r"C:\Users\you\AppData\Local\Programs\Purge",
                                         log=r"C:\Data\update-setup.log")
        self.assertEqual(args, [r"C:\Temp\Purge-Setup-2.2.0-x64.exe", "/SP-", "/VERYSILENT",
                                "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS",
                                r"/DIR=C:\Users\you\AppData\Local\Programs\Purge",
                                "/CURRENTUSER", r"/LOG=C:\Data\update-setup.log"])
        all_users = purge.silent_install_args("s.exe", r"C:\Program Files\Purge", all_users=True)
        self.assertIn("/ALLUSERS", all_users)
        self.assertNotIn("/CURRENTUSER", all_users)

    def test_helper_waits_relaunches_and_cleans(self):
        script = purge.update_helper_script()
        for needle in ("Wait-Process", "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
                       "/CLOSEAPPLICATIONS", "Start-Process -FilePath $Exe",
                       "Remove-Item $Setup", "Remove-Item $PSCommandPath",
                       "Makerxm800/PurgeUninstaller/releases"):
            self.assertIn(needle, script)

    def test_launch_is_hidden_and_detached(self):
        calls = []
        cmd = purge.launch_silent_update(r"C:\Temp\setup.exe", installed_info(),
                                         popen=lambda c, **kw: calls.append((c, kw)), pid=4242)
        self.assertEqual(cmd[0], "powershell")
        self.assertIn("Hidden", cmd)
        self.assertNotIn("-AllUsers", cmd)
        self.assertTrue(os.path.exists(os.path.join(purge.DATA, "updates", "update-helper.ps1")))

    def test_portable_detection(self):
        folder = tempfile.mkdtemp(prefix="purge-portable-")
        exe = os.path.join(folder, "Purge.exe")
        open(exe, "wb").close()
        info = purge.install_info(exe=exe, frozen=True, environ={"LOCALAPPDATA": folder})
        self.assertTrue(info["portable"])
        open(os.path.join(folder, "unins000.exe"), "wb").close()
        info = purge.install_info(exe=exe, frozen=True, environ={"LOCALAPPDATA": folder})
        self.assertTrue(info["installed"] and not info["portable"])
        # Running from source is never "installed".
        info = purge.install_info(exe=exe, frozen=False, environ={})
        self.assertTrue(info["portable"])


class TestUpdateJob(unittest.TestCase):
    def run_job(self, mode="silent", info=None, launcher=None, opener=None, fetch=None):
        job = "test-" + os.urandom(4).hex()
        exits = []
        purge._update_install_job(
            job, mode=mode, fetch=fetch or (lambda u: payload()),
            opener=opener or (lambda url: FakeResponse(SETUP_BYTES)),
            launcher=launcher or (lambda setup, info, d: None),
            exit_fn=lambda: exits.append(True), info=info or installed_info(), arch="x64")
        return purge.JOBS[job], exits

    def test_silent_success_closes_only_after_helper_starts(self):
        launched = []
        j, exits = self.run_job(launcher=lambda setup, info, d: launched.append((setup, d)))
        self.assertTrue(j["ok"] and j["phase"] == "restarting")
        self.assertEqual(len(launched), 1)
        # exit is scheduled on a timer; give it a moment
        import time
        for _ in range(30):
            if exits:
                break
            time.sleep(0.1)
        self.assertEqual(exits, [True])

    def test_launch_failure_keeps_app_open_with_error(self):
        def boom(setup, info, d):
            raise OSError("powershell blocked")
        j, exits = self.run_job(launcher=boom)
        self.assertFalse(j["ok"])
        self.assertIn("powershell blocked", j["msg"])
        self.assertTrue(j["setup_ready"])  # wizard fallback can reuse the download
        self.assertEqual(exits, [])

    def test_download_failure_keeps_app_open(self):
        j, exits = self.run_job(opener=lambda url: FakeResponse(SETUP_BYTES[:-5]))
        self.assertFalse(j["ok"])
        self.assertIn("incomplete", j["msg"])
        self.assertEqual(exits, [])

    def test_portable_silent_refused_but_install_mode_works(self):
        info = installed_info(installed=False, portable=True, dir=r"D:\Portable\Purge")
        j, exits = self.run_job(info=info)
        self.assertFalse(j["ok"])
        self.assertIn("portable", j["msg"])
        self.assertEqual(exits, [])
        launched = []
        j, _ = self.run_job(mode="install", info=info,
                            launcher=lambda setup, i, d: launched.append(d))
        self.assertTrue(j["ok"])
        self.assertEqual(launched, [info["default_dir"]])  # never the portable folder

    def test_wizard_fallback_opens_installer_and_stays_open(self):
        opened = []
        job = "test-wiz"
        purge._update_install_job(job, mode="wizard", fetch=lambda u: payload(),
                                  opener=lambda url: FakeResponse(SETUP_BYTES),
                                  wizard=lambda p: opened.append(p),
                                  info=installed_info(), arch="x64")
        j = purge.JOBS[job]
        self.assertTrue(j["ok"] and j["phase"] == "wizard")
        self.assertEqual(len(opened), 1)

    def test_no_newer_version_is_honest(self):
        j, exits = self.run_job(fetch=lambda u: payload("2.1.0"))
        self.assertFalse(j["ok"])
        self.assertIn("latest version", j["msg"])
        self.assertEqual(exits, [])


class TestDemoAndSettings(unittest.TestCase):
    def test_demo_blocks_install_endpoint(self):
        self.assertIn("/api/update_install", purge._DESTRUCTIVE)
        r = purge.api_update_check({}, {})
        self.assertTrue(r["demo"] and not r["can_silent"])

    def test_auto_check_toggle_persists(self):
        purge.api_settings({}, {"update_auto": True})
        self.assertTrue(purge.settings()["update_auto"])
        purge.api_settings({}, {"update_auto": False})
        self.assertFalse(purge.settings()["update_auto"])


if __name__ == "__main__":
    unittest.main()
