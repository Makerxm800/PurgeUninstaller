"""Outside-frame tests (2.1.1): the window titlebar/border follows the
appearance mode + style. Style->colour derivation for all 10 styles (synced
with the CSS variables), DWM attribute calls mocked with exact attrs/values
and fallback order, settings changes triggering the frame path, startup
background from saved appearance, Device OS flip via the UI hint, macOS
appearance names, and every failure staying non-fatal."""
import ctypes
import json
import os
import re
import sys
import tempfile
import unittest

os.environ["PURGE_DEMO"] = "1"
os.environ["PURGE_DATA_DIR"] = tempfile.mkdtemp(prefix="purge-frame-test-")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import purge  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
with open(os.path.join(ROOT, "ui", "index.html"), encoding="utf-8") as f:
    UI = f.read()

DARK = ["midnight", "aurora", "ocean", "violet", "ember", "graphite", "sunset"]
LIGHT = ["daylight", "paper", "ice"]


def css_vars(name):
    m = re.search(r'\[data-theme="%s"\]\{([^}]+)\}' % name, UI)
    assert m, name
    return dict(re.findall(r"(--[\w-]+):(#[0-9a-fA-F]{6})", m.group(1)))


def luminance(hexcolor):
    h = hexcolor.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


class FakeDwm:
    """Records DwmSetWindowAttribute calls; fail_attrs return an error HR."""

    def __init__(self, fail_attrs=()):
        self.calls = []
        self.fail_attrs = set(fail_attrs)

    def DwmSetWindowAttribute(self, hwnd, attr, ptr, size):
        value = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_uint)).contents.value
        self.calls.append((hwnd.value, attr, value, size))
        return 0x80070057 if attr in self.fail_attrs else 0


class FakeUser32:
    def __init__(self, hwnd=4242, pid=None):
        self.hwnd = hwnd
        self.pid = os.getpid() if pid is None else pid
        self.pos_calls = []

    def FindWindowW(self, _cls, title):
        assert title == "Purge"
        return self.hwnd

    def GetWindowThreadProcessId(self, hwnd, pid_ptr):
        ctypes.cast(pid_ptr, ctypes.POINTER(ctypes.c_ulong)).contents.value = self.pid
        return 1

    def SetWindowPos(self, *args):
        self.pos_calls.append(args)
        return 1


def write_settings(obj):
    with open(os.path.join(purge.DATA, "settings.json"), "w", encoding="utf-8") as f:
        json.dump(obj, f)


class TestFrameColors(unittest.TestCase):
    def test_base_table_matches_css_variables(self):
        for name in DARK + LIGHT:
            v = css_vars(name)
            bg, panel, line, accent, text = purge.FRAME_BASE[name]
            self.assertEqual((bg, panel, line, accent, text),
                             (v["--bg"], v["--panel"], v["--line"],
                              v["--a1"], v["--text"]), name)

    def test_dark_styles_dark_caption_light_text(self):
        for name in DARK:
            c = purge.frame_colors(name)
            self.assertTrue(c["dark"], name)
            self.assertLess(luminance(c["caption"]), 0.25, name)
            self.assertGreater(luminance(c["text"]), 0.75, name)
            self.assertLess(luminance(c["background"]), 0.15, name)

    def test_light_styles_light_caption_dark_text(self):
        for name in LIGHT:
            c = purge.frame_colors(name)
            self.assertFalse(c["dark"], name)
            self.assertGreater(luminance(c["caption"]), 0.8, name)
            self.assertLess(luminance(c["text"]), 0.2, name)
            self.assertGreater(luminance(c["background"]), 0.8, name)

    def test_border_is_theme_border_mix_and_tinted(self):
        for name in DARK + LIGHT:
            v = css_vars(name)
            c = purge.frame_colors(name)
            self.assertEqual(c["border"], purge._mix(v["--line"], v["--a1"], 34), name)
            h = c["border"].lstrip("#")
            channels = {h[i:i + 2] for i in (0, 2, 4)}
            self.assertGreater(len(channels), 1, name)

    def test_caption_tinted_toward_accent(self):
        for name in DARK + LIGHT:
            v = css_vars(name)
            c = purge.frame_colors(name)
            pct = 16 if name in DARK else 7
            self.assertEqual(c["caption"], purge._mix(v["--panel"], v["--a1"], pct), name)
            self.assertNotEqual(c["caption"], v["--panel"], name)

    def test_unknown_theme_falls_back(self):
        self.assertEqual(purge.frame_colors("nope")["theme"], "midnight")

    def test_mac_backend_same_colors(self):
        import purge_mac
        for name in DARK + LIGHT:
            self.assertEqual(purge_mac.frame_colors(name),
                             purge.frame_colors(name), name)


class TestEffectiveTheme(unittest.TestCase):
    S = {"appearance_mode": "device", "dark_theme": "sunset",
         "light_theme": "ice"}

    def test_dark_and_light_modes(self):
        s = dict(self.S, appearance_mode="dark")
        self.assertEqual(purge._effective_theme(s), "sunset")
        s = dict(self.S, appearance_mode="light")
        self.assertEqual(purge._effective_theme(s), "ice")

    def test_device_follows_os(self):
        self.assertEqual(purge._effective_theme(self.S, os_light=True), "ice")
        self.assertEqual(purge._effective_theme(self.S, os_light=False), "sunset")
        self.assertEqual(purge._effective_theme(self.S, os_light=None,
                                                hint="ice"), "ice")

    def test_hint_only_trusted_in_device(self):
        s = dict(self.S, appearance_mode="dark")
        self.assertEqual(purge._effective_theme(s, hint="ice"), "sunset")
        self.assertEqual(purge._effective_theme(self.S, hint="bogus",
                                                os_light=False), "sunset")


class TestDwmApply(unittest.TestCase):
    def test_exact_attrs_and_values_dark(self):
        dwm, u32 = FakeDwm(), FakeUser32()
        r = purge.apply_frame(theme="midnight", hwnd=777, dwm=dwm, user32=u32)
        self.assertTrue(r["ok"])
        self.assertEqual(r["applied"], [20, 35, 34, 36])
        c = purge.frame_colors("midnight")
        self.assertEqual(dwm.calls, [
            (777, 20, 1, 4),
            (777, 35, purge._colorref(c["caption"]), 4),
            (777, 34, purge._colorref(c["border"]), 4),
            (777, 36, purge._colorref(c["text"]), 4),
        ])
        self.assertEqual(len(u32.pos_calls), 1)

    def test_light_style_immersive_off(self):
        dwm = FakeDwm()
        r = purge.apply_frame(theme="daylight", hwnd=777, dwm=dwm,
                              user32=FakeUser32())
        self.assertTrue(r["ok"])
        self.assertEqual(dwm.calls[0], (777, 20, 0, 4))
        c = purge.frame_colors("daylight")
        self.assertEqual(dwm.calls[1][2], purge._colorref(c["caption"]))

    def test_immersive_fallback_attr_19(self):
        dwm = FakeDwm(fail_attrs={20})
        r = purge.apply_frame(theme="ocean", hwnd=777, dwm=dwm,
                              user32=FakeUser32())
        self.assertTrue(r["ok"])
        self.assertEqual([c[1] for c in dwm.calls], [20, 19, 35, 34, 36])

    def test_older_windows_immersive_only_still_ok(self):
        dwm = FakeDwm(fail_attrs={35, 34, 36})
        r = purge.apply_frame(theme="ember", hwnd=777, dwm=dwm,
                              user32=FakeUser32())
        self.assertTrue(r["ok"])
        self.assertEqual(r["applied"], [20])

    def test_all_rejected_is_reported_not_raised(self):
        dwm = FakeDwm(fail_attrs={20, 19, 35, 34, 36})
        r = purge.apply_frame(theme="ember", hwnd=777, dwm=dwm,
                              user32=FakeUser32())
        self.assertFalse(r["ok"])
        self.assertEqual(r["applied"], [])

    def test_dwm_exception_is_non_fatal(self):
        class Boom:
            def DwmSetWindowAttribute(self, *a):
                raise OSError("dwmapi missing")
        r = purge.apply_frame(theme="ember", hwnd=777, dwm=Boom(),
                              user32=FakeUser32())
        self.assertFalse(r["ok"])
        self.assertIn("error", r)

    def test_no_window_is_non_fatal(self):
        u32 = FakeUser32(hwnd=0)
        r = purge.apply_frame(theme="ember", dwm=FakeDwm(), user32=u32)
        self.assertFalse(r["ok"])
        self.assertEqual(r["skipped"], "no-window")

    def test_find_window_requires_own_pid(self):
        self.assertEqual(purge._find_hwnd(user32=FakeUser32(hwnd=99)), 99)
        other = FakeUser32(hwnd=99, pid=os.getpid() + 12345)
        self.assertIsNone(purge._find_hwnd(user32=other))

    def test_not_windows_skips_cleanly(self):
        if sys.platform == "win32":
            self.skipTest("windows host")
        r = purge.apply_frame(theme="midnight")
        self.assertEqual(r["skipped"], "not-windows")


class TestSettingsTriggerFrame(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.real = purge.apply_frame
        purge.apply_frame = lambda **kw: self.calls.append(kw)

    def tearDown(self):
        purge.apply_frame = self.real

    def test_appearance_save_triggers_frame(self):
        write_settings({"appearance_mode": "dark", "dark_theme": "midnight",
                        "light_theme": "daylight"})
        purge.api_settings({}, {"appearance_mode": "light",
                                "light_theme": "paper",
                                "effective_theme": "paper"})
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["s"]["appearance_mode"], "light")
        self.assertEqual(self.calls[0]["hint"], "paper")

    def test_device_os_flip_hint_triggers_frame(self):
        write_settings({"appearance_mode": "device", "dark_theme": "sunset",
                        "light_theme": "ice"})
        purge.api_settings({}, {"effective_theme": "ice"})
        self.assertEqual(self.calls[0]["hint"], "ice")
        self.assertNotIn("effective_theme", purge.settings())

    def test_frame_failure_never_breaks_settings(self):
        def boom(**kw):
            raise RuntimeError("frame exploded")
        purge.apply_frame = boom
        s = purge.api_settings({}, {"appearance_mode": "dark"})
        self.assertEqual(s["appearance_mode"], "dark")


class TestStartupBackground(unittest.TestCase):
    def test_background_from_saved_appearance(self):
        for mode, theme in (("dark", "sunset"), ("light", "paper")):
            write_settings({"appearance_mode": mode, "dark_theme": "sunset",
                            "light_theme": "paper"})
            eff = purge._effective_theme(purge.settings())
            self.assertEqual(eff, theme)
            bg = purge.frame_colors(eff)["background"]
            self.assertEqual(bg, css_vars(theme)["--bg"])
        for fn in ("purge.py", "purge_mac.py"):
            with open(os.path.join(ROOT, fn), encoding="utf-8") as f:
                src = f.read()
            self.assertNotIn('background_color="#', src, fn)
            self.assertIn('background_color=frame_colors(eff)["background"]',
                          src, fn)


class TestMacAppearance(unittest.TestCase):
    def fake(self, mode):
        import purge_mac
        applied = []

        class Native:
            def setAppearance_(self, appearance):
                applied.append(appearance)

        class Window:
            native = Native()

        class NSAppearance:
            @staticmethod
            def appearanceNamed_(name):
                return ("appearance", name)

        class AppKit:
            pass
        AppKit.NSAppearance = NSAppearance
        s = {"appearance_mode": mode, "dark_theme": "midnight",
             "light_theme": "daylight"}
        r = purge_mac.apply_frame(s=s, window=Window(), appkit=AppKit)
        return r, applied

    def test_dark_light_device_names(self):
        r, applied = self.fake("dark")
        self.assertTrue(r["ok"])
        self.assertEqual(applied, [("appearance", "NSAppearanceNameDarkAqua")])
        r, applied = self.fake("light")
        self.assertEqual(applied, [("appearance", "NSAppearanceNameAqua")])
        r, applied = self.fake("device")
        self.assertEqual(applied, [None])

    def test_mac_no_window_non_fatal(self):
        import purge_mac
        old = purge_mac._WINDOW
        purge_mac._WINDOW = None
        try:
            r = purge_mac.apply_frame(s={"appearance_mode": "dark",
                                         "dark_theme": "midnight",
                                         "light_theme": "daylight"})
            self.assertEqual(r["skipped"], "no-window")
        finally:
            purge_mac._WINDOW = old


class TestSingleSelectionUi(unittest.TestCase):
    def test_one_selected_card_logic(self):
        self.assertIn('const use=inUse()===k', UI)
        self.assertIn('class="th${use?" on":""}"', UI)
        self.assertIn('c.classList.toggle("on",u)', UI)
        self.assertNotIn('chosen?" on"', UI)
        self.assertNotIn('classList.toggle("on",chosen)', UI)
        self.assertNotIn(">Selected<", UI)
        self.assertIn('class="themes" role="radiogroup"', UI)
        self.assertIn('class="modes" role="radiogroup"', UI)
        self.assertIn("syncModes", UI)

    def test_outer_edge_and_heading(self):
        self.assertIn("body::after", UI)
        self.assertIn("border:1px solid var(--border)", UI)
        self.assertIn("Style · Optional", UI)


if __name__ == "__main__":
    unittest.main()
