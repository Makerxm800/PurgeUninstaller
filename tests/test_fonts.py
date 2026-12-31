"""Bundled-font tests: the whole app uses Plus Jakarta Sans (JetBrains Mono
for paths/registry keys), shipped as local woff2 files — no network fonts,
no screen left on the old system stack, close buttons fade only."""
import os
import re
import sys
import tempfile
import unittest

os.environ["PURGE_DEMO"] = "1"
os.environ["PURGE_DATA_DIR"] = tempfile.mkdtemp(prefix="purge-test-")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import purge  # noqa: E402
import purge_mac  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
with open(os.path.join(ROOT, "ui", "index.html"), encoding="utf-8") as f:
    UI = f.read()

FACES = re.findall(
    r'@font-face\{font-family:"([^"]+)";src:url\("([^"]+)"\) format\("woff2"\);'
    r'font-weight:(\d+);font-style:normal;font-display:swap\}', UI)


class TestBundledFonts(unittest.TestCase):
    def test_faces_cover_used_weights(self):
        jakarta = sorted(int(w) for fam, _u, w in FACES if fam == "Plus Jakarta Sans")
        mono = sorted(int(w) for fam, _u, w in FACES if fam == "JetBrains Mono")
        self.assertEqual(jakarta, [400, 500, 600, 700, 800])
        self.assertEqual(mono, [400, 600])
        used = {int(w) for w in re.findall(r"font-weight:(\d+)", UI)}
        self.assertTrue(used <= set(jakarta), f"weights without a face: {used - set(jakarta)}")

    def test_font_files_exist_and_are_real_woff2(self):
        total = 0
        for _fam, url, _w in FACES:
            path = os.path.join(ROOT, "ui", url.lstrip("/"))
            self.assertTrue(os.path.isfile(path), url)
            with open(path, "rb") as f:
                data = f.read()
            self.assertEqual(data[:4], b"wOF2", url)
            self.assertGreater(len(data), 5000, url)
            total += len(data)
        self.assertLess(total, 500_000)

    def test_whole_app_stack_and_no_external_fonts(self):
        self.assertIn('--font:"Plus Jakarta Sans"', UI)
        self.assertIn('--mono:"JetBrains Mono"', UI)
        self.assertIn("font-family:var(--font)", UI)
        self.assertIn("font-family:var(--mono)", UI)
        self.assertNotIn("Segoe UI Variable", UI)
        self.assertNotIn("fonts.googleapis", UI)
        self.assertNotIn("fonts.gstatic", UI)
        for _fam, url, _w in FACES:
            self.assertTrue(url.startswith("/fonts/"), url)

    def test_backends_serve_fonts_whitelist_only(self):
        for mod in (purge, purge_mac):
            for _fam, url, _w in FACES:
                self.assertIn(url, mod.STATIC)
                rel, ctype = mod.STATIC[url]
                self.assertEqual(ctype, "font/woff2")
                self.assertEqual(rel, url.lstrip("/"))
                self.assertTrue(os.path.isfile(os.path.join(mod.UI_DIR, rel)), rel)
            # nothing in the whitelist can escape ui/
            for rel, _ct in mod.STATIC.values():
                self.assertNotIn("..", rel)
                self.assertFalse(os.path.isabs(rel))

    def test_specs_ship_ui_tree_including_fonts(self):
        for spec in ("Purge.spec", "Purge-mac.spec"):
            with open(os.path.join(ROOT, spec), encoding="utf-8") as f:
                text = f.read()
            self.assertIn('datas = [("ui", "ui")]', text, spec)
            self.assertIn("ui/fonts", text, spec)

    def test_license_texts_ship_and_are_credited(self):
        for name in ("OFL-PlusJakartaSans.txt", "OFL-JetBrainsMono.txt"):
            with open(os.path.join(ROOT, "ui", "fonts", name), encoding="utf-8") as f:
                self.assertIn("SIL Open Font License", f.read(), name)
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
            readme = f.read()
        self.assertIn("Plus Jakarta Sans", readme)
        self.assertIn("JetBrains Mono", readme)
        self.assertIn("not original to Purge", readme)

    def test_close_buttons_fade_only_no_spin(self):
        m = re.search(r"\.x,\.dx\{([^}]+)\}", UI)
        self.assertIsNotNone(m)
        self.assertIn("width:36px", m.group(1))
        self.assertIn("height:36px", m.group(1))
        self.assertNotIn("transform", m.group(1))
        hover = re.search(r"\.x:hover,\.dx:hover\{([^}]+)\}", UI)
        self.assertIsNotNone(hover)
        self.assertIn("#e81123", hover.group(1))  # obvious red hover, like Windows
        self.assertNotIn("rotate", hover.group(1))
        self.assertNotIn(".dx:hover{color:var(--text);transform:rotate", UI)


if __name__ == "__main__":
    unittest.main()
