"""The browser-side "export as a website" builder (web/export.js), run under Node with a fake browser."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
class ExportTests(unittest.TestCase):
    def build(self, include_name=False):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        out = tmp / "out.zip"
        r = subprocess.run(["node", str(ROOT / "tests" / "export_harness.js"), str(ROOT / "web"), str(out),
                            "1" if include_name else "0"], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return out, json.loads(Path(str(out) + ".json").read_text())

    def test_zip_is_valid_and_complete(self):
        out, info = self.build()
        with zipfile.ZipFile(out) as z:
            self.assertIsNone(z.testzip())  # every CRC matches
            names = z.namelist()
            self.assertEqual(sorted(names), sorted(["index.html", "app.js", "share.js", "style.css", "data.js", "vercel.json",
                                                    "robots.txt", "READ-ME-FIRST.txt"]))
            self.assertEqual(z.read("app.js").decode(), (ROOT / "web" / "app.js").read_text())  # same front-end as the server
            index = z.read("index.html").decode()
            self.assertIn('<script src="data.js"></script>', index)
            self.assertNotIn("setup.js", index)       # no sign-in/settings screens in a static site
            self.assertNotIn("export.js", index)      # and no export button
            self.assertIn('name="robots" content="noindex, nofollow"', index)
            self.assertLess(index.index("data.js"), index.index("app.js"))  # data first, so app.js sees it
            headers = json.loads(z.read("vercel.json"))["headers"][0]["headers"]
            self.assertIn("X-Robots-Tag", {h["key"] for h in headers})
            self.assertIn("Disallow: /", z.read("robots.txt").decode())
        self.assertEqual(info["filename"], "replay-2025.zip")

    def test_artwork_is_embedded_once_and_missing_is_tolerated(self):
        out, info = self.build()
        # ar1 is used at 160 (twice) and 480; the share picture adds ar2 and al9. al/2 has a slash in its key.
        self.assertEqual(sorted(info["requested"]), sorted([
            "/art/artist/ar1?w=160", "/art/artist/ar1?w=480", "/art/album/al%2F2?w=160",
            "/art/album/missing1?w=160", "/art/artist/ar2?w=160", "/art/album/al9?w=160"]))
        self.assertEqual(info["art"], {"found": 5, "missing": 1})
        data = zipfile.ZipFile(out).read("data.js").decode()
        payload = json.loads(re.match(r"window\.REPLAY_STATIC = (.*);\n$", data, re.S).group(1))
        self.assertTrue(payload["art"]["artist:ar1:480"].startswith("data:image/jpeg;base64,"))
        self.assertIn("album:al/2:160", payload["art"])  # keyed by the real key, not the URL-encoded one
        self.assertNotIn("album:missing1:160", payload["art"])

    def test_personal_details_are_removed(self):
        out, _ = self.build()
        data = zipfile.ZipFile(out).read("data.js").decode()
        self.assertNotIn("Secret Name", data)
        self.assertNotIn("Europe/London", data)
        payload = json.loads(re.match(r"window\.REPLAY_STATIC = (.*);\n$", data, re.S).group(1))
        self.assertEqual(payload["report"]["meta"]["account"], {"id": 0, "name": ""})
        out2, _ = self.build(include_name=True)
        self.assertIn("Secret Name", zipfile.ZipFile(out2).read("data.js").decode())  # only when asked

    @unittest.skipUnless(shutil.which("unzip"), "unzip is not installed")
    def test_real_unzip_accepts_it(self):
        out, _ = self.build()
        r = subprocess.run(["unzip", "-t", str(out)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
