"""Appearance tests: Dark / Light / Device mode first, theme names below.
Every theme defines the full variable set (borders included), dark themes
are genuinely distinct, text contrast is readable, old single-"theme"
settings migrate, mode + theme choices persist, and no hard-coded grey
border colours creep back in."""
import json
import os
import re
import sys
import tempfile
import unittest

os.environ["PURGE_DEMO"] = "1"
os.environ["PURGE_DATA_DIR"] = tempfile.mkdtemp(prefix="purge-test-")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import purge  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
with open(os.path.join(ROOT, "ui", "index.html"), encoding="utf-8") as f:
    UI = f.read()

REQUIRED = ["--bg", "--bg2", "--panel", "--card", "--card2", "--line", "--bd2",
            "--text", "--mut", "--a1", "--a2", "--hover", "--hover2", "--pop",
            "--sw", "--chk", "--toastbg", "--thumb", "--thumb2", "--dot",
            "--shade", "--ov", "--kbbg", "--kbbd", "--kbfg", "--ok", "--bad", "--warn"]
DARK = ["midnight", "aurora", "ocean", "violet", "ember", "graphite", "sunset"]
LIGHT = ["daylight", "paper", "ice"]


def theme_vars(name):
    m = re.search(r'\[data-theme="%s"\]\{([^}]+)\}' % name, UI)
    assert m, name
    return dict(re.findall(r"(--[\w-]+):([^;]+)", m.group(1)))


def luminance(hexcolor):
    h = hexcolor.lstrip("#")[:6]
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))

    def f(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a, b):
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


class TestThemeDefinitions(unittest.TestCase):
    def test_every_theme_defines_every_var(self):
        for name in DARK + LIGHT:
            v = theme_vars(name)
            for var in REQUIRED:
                self.assertIn(var, v, f"{name} missing {var}")
            self.assertIn("color-scheme:" + ("dark" if name in DARK else "light"),
                          re.search(r'\[data-theme="%s"\]\{([^}]+)\}' % name, UI).group(1))

    def test_dark_themes_are_distinct_and_layered(self):
        bgs, accents = set(), set()
        for name in DARK:
            v = theme_vars(name)
            bgs.add(v["--bg"])
            accents.add(v["--a1"])
            # Layered: bg, panel, card, card2 all different, none pure black.
            layers = {v["--bg"], v["--panel"], v["--card"], v["--card2"]}
            self.assertEqual(len(layers), 4, name)
            self.assertNotIn("#000000", layers)
            self.assertNotEqual(v["--bg"], v["--bg2"], name)
        self.assertEqual(len(bgs), len(DARK))
        self.assertEqual(len(accents), len(DARK))

    def test_borders_are_tinted_not_grey(self):
        for name in DARK + LIGHT:
            v = theme_vars(name)
            for var in ("--line", "--bd2"):
                h = v[var].lstrip("#")[:6]
                r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
                self.assertGreater(max(r, g, b) - min(r, g, b), 18,
                                   f"{name} {var} looks grey: {v[var]}")

    def test_text_contrast_readable(self):
        for name in DARK + LIGHT:
            v = theme_vars(name)
            self.assertGreaterEqual(contrast(v["--text"], v["--card"]), 7, name)
            self.assertGreaterEqual(contrast(v["--mut"], v["--card"]), 4.5,
                                    f"{name} secondary text too dim")
            self.assertGreaterEqual(contrast(v["--mut"], v["--bg"]), 4.5, name)


class TestPicker(unittest.TestCase):
    def test_mode_first_then_one_style_list(self):
        # Dark / Light / Device mode selector first, then ONE Style list:
        # no separated dark/light sections, no tag pills.
        self.assertLess(UI.index("Appearance mode"), UI.index("Style · Optional"))
        self.assertIn("Pick the colours you like", UI)
        self.assertNotIn("Dark themes", UI)
        self.assertNotIn("Light themes", UI)
        self.assertNotIn('class="tk"', UI)
        for label in ('"Dark"', '"Light"', '"Device"', "Dark mode, always",
                      "Light mode, always", "Follows your system"):
            self.assertIn(label, UI)
        for name in DARK + LIGHT:
            self.assertIn(f'"{name}"', UI)
        # Normal plain descriptions, and Light is the mode now, not a style.
        for desc in ("Black with crimson", "Black-green with teal",
                     "Navy with blue", "Purple with magenta",
                     "Charcoal with amber", "Grey with silver",
                     "Plum, pink and orange", "White with crimson",
                     "Warm cream", "White with pale blue"):
            self.assertIn(desc, UI)
        self.assertIn('"Daylight"', UI)
        # Exactly the 3 new styles carry the NEW tag.
        self.assertEqual(UI.count('"new"]'), 3)
        self.assertIn('<span class="newtag">NEW</span>', UI)
        self.assertNotIn('"Match system"', UI)
        self.assertNotIn('[data-theme="light"]', UI)
        # Single-selection system (2.1.1): clicking a style always applies
        # it and the mode follows, also from Device. Exactly one card is
        # marked (the applied style, "In use"); the remembered other-scheme
        # pick is never dashed/badged, so two cards cannot look selected.
        self.assertIn("ap.appearance_mode=kind", UI)
        self.assertNotIn('if(ap.appearance_mode!=="device")ap.appearance_mode=kind', UI)
        self.assertNotIn("Saved for when your system is in", UI)
        self.assertIn('role="radiogroup"', UI)
        self.assertIn('role="radio"', UI)
        self.assertIn("In use", UI)
        self.assertNotIn(">Selected<", UI)
        self.assertNotIn(".th.on:not(.inuse)", UI)
        self.assertIn("Style · Optional", UI)
        self.assertIn("ArrowRight", UI)

    def test_coming_soon_items_are_honest_placeholders(self):
        for name in ("Outdated apps", "Disk space map",
                     "Scheduled cleanup", "Duplicate finder"):
            self.assertIn(name, UI)
        self.assertIn("Coming soon", UI)
        self.assertIn("not in this version yet", UI)
        self.assertIn("Nothing here runs or scans anything today", UI)
        # No backend endpoint pretends to implement them.
        with open(os.path.join(ROOT, "purge.py"), encoding="utf-8") as f:
            backend = f.read()
        for name in ("outdated", "disk_space_map", "scheduled_cleanup",
                     "duplicate_finder"):
            self.assertNotIn(name, backend)

    def test_device_mode_uses_chosen_pair_live(self):
        # Device picks light_theme by day, dark_theme at night, and follows
        # OS changes without a restart (matchMedia change listener).
        self.assertIn('matchMedia("(prefers-color-scheme: light)")', UI)
        self.assertIn('addEventListener("change"', UI)
        self.assertIn('appearance_mode==="device"', UI)
        self.assertIn("a.light_theme:a.dark_theme", UI)

    def test_no_hardcoded_grey_borders(self):
        # Border declarations must go through the theme variables.
        bad = re.findall(r"border(?:-\w+)?:[^;}]*#(?:[0-9a-fA-F]{3,8})\b", UI)
        self.assertEqual(bad, [])
        self.assertIn("--border:color-mix", UI)
        self.assertIn("--border-strong:color-mix", UI)


def write_settings(obj):
    with open(os.path.join(purge.DATA, "settings.json"), "w", encoding="utf-8") as f:
        json.dump(obj, f)


class TestMigrationAndPersistence(unittest.TestCase):
    def tearDown(self):
        write_settings({"appearance_mode": "dark", "dark_theme": "midnight",
                        "light_theme": "daylight"})

    def test_legacy_theme_values_migrate(self):
        cases = {
            "midnight": ("dark", "midnight", "daylight"),
            "aurora": ("dark", "aurora", "daylight"),
            "ocean": ("dark", "ocean", "daylight"),
            "violet": ("dark", "violet", "daylight"),
            "ember": ("dark", "ember", "daylight"),
            "dark": ("dark", "midnight", "daylight"),      # very old versions
            "light": ("light", "midnight", "daylight"),     # renamed Daylight
            "paper": ("light", "midnight", "paper"),
            "system": ("device", "midnight", "daylight"),
            "match": ("device", "midnight", "daylight"),
        }
        for old, (mode, dark, light) in cases.items():
            write_settings({"theme": old, "accent": "crimson"})
            s = purge.settings()
            self.assertEqual(
                (s["appearance_mode"], s["dark_theme"], s["light_theme"]),
                (mode, dark, light), old)
            self.assertNotIn("accent", s)  # dead setting dropped

    def test_fresh_install_defaults(self):
        write_settings({})
        s = purge.settings()
        self.assertEqual(
            (s["appearance_mode"], s["dark_theme"], s["light_theme"]),
            ("device", "midnight", "daylight"))

    def test_invalid_values_fall_back(self):
        write_settings({"appearance_mode": "banana", "theme": "banana",
                        "dark_theme": "daylight", "light_theme": "ember"})
        s = purge.settings()
        self.assertEqual(
            (s["appearance_mode"], s["dark_theme"], s["light_theme"]),
            ("device", "midnight", "daylight"))
        write_settings({"appearance_mode": "light", "light_theme": "light"})
        self.assertEqual(purge.settings()["light_theme"], "daylight")

    def test_mode_and_theme_pair_persist_round_trip(self):
        purge.api_settings({}, {"appearance_mode": "device",
                                "dark_theme": "ocean", "light_theme": "paper"})
        s = purge.settings()
        self.assertEqual(
            (s["appearance_mode"], s["dark_theme"], s["light_theme"]),
            ("device", "ocean", "paper"))
        # Derived legacy value keeps an older Purge opening the same way.
        self.assertEqual(s["theme"], "system")
        purge.api_settings({}, {"appearance_mode": "dark"})
        s = purge.settings()
        self.assertEqual((s["appearance_mode"], s["dark_theme"], s["theme"]),
                         ("dark", "ocean", "ocean"))  # light pick remembered
        self.assertEqual(s["light_theme"], "paper")
        purge.api_settings({}, {"appearance_mode": "light"})
        self.assertEqual(purge.settings()["theme"], "paper")

    def test_legacy_payload_still_accepted(self):
        purge.api_settings({}, {"theme": "ember"})
        s = purge.settings()
        self.assertEqual((s["appearance_mode"], s["dark_theme"]), ("dark", "ember"))
        purge.api_settings({}, {"theme": "light"})
        s = purge.settings()
        self.assertEqual((s["appearance_mode"], s["light_theme"]),
                         ("light", "daylight"))

    def test_mac_backend_same_migration(self):
        import purge_mac
        old_data = purge_mac.DATA
        purge_mac.DATA = purge.DATA
        try:
            write_settings({"theme": "violet"})
            s = purge_mac.settings()
            self.assertEqual((s["appearance_mode"], s["dark_theme"]),
                             ("dark", "violet"))
            purge_mac.api_settings({}, {"appearance_mode": "device",
                                        "dark_theme": "ember",
                                        "light_theme": "paper"})
            s = purge_mac.settings()
            self.assertEqual(
                (s["appearance_mode"], s["dark_theme"], s["light_theme"]),
                ("device", "ember", "paper"))
        finally:
            purge_mac.DATA = old_data


if __name__ == "__main__":
    unittest.main()
