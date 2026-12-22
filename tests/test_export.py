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
    def build(self, name="", pronouns="", suggestions=True):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        out = tmp / "out.zip"
        r = subprocess.run(["node", str(ROOT / "tests" / "export_harness.js"), str(ROOT / "web"), str(out),
                            name, pronouns, "1" if suggestions else "0"], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return out, json.loads(Path(str(out) + ".json").read_text())

    def test_zip_is_valid_and_complete(self):
        out, info = self.build()
        with zipfile.ZipFile(out) as z:
            self.assertIsNone(z.testzip())  # every CRC matches
            names = z.namelist()
            self.assertEqual(sorted(names), sorted(["index.html", "app.js", "share.js", "wording.js", "style.css", "data.js",
                                                    "vercel.json", "robots.txt", "READ-ME-FIRST.txt"]))
            self.assertEqual(z.read("app.js").decode(), (ROOT / "web" / "app.js").read_text())  # same front-end as the server
            index = z.read("index.html").decode()
            self.assertIn('<script src="data.js"></script>', index)
            self.assertNotIn("setup.js", index)       # no sign-in/settings screens in a static site
            self.assertNotIn("export.js", index)      # and no export button
            self.assertIn('name="robots" content="noindex, nofollow"', index)
            self.assertLess(index.index("data.js"), index.index("app.js"))  # data first, so app.js sees it
            self.assertLess(index.index("wording.js"), index.index("app.js"))
            self.assertIn("<title>2025 in music · RePlay</title>", index)
            headers = json.loads(z.read("vercel.json"))["headers"][0]["headers"]
            self.assertIn("X-Robots-Tag", {h["key"] for h in headers})
            self.assertIn("Disallow: /", z.read("robots.txt").decode())
        self.assertEqual(info["filename"], "replay-2025.zip")

    def test_artwork_is_embedded_once_and_missing_is_tolerated(self):
        out, info = self.build()
        # ar1 is used at 160 (twice) and 480; the share picture adds ar2 and al9. al/2 has a slash in its key.
        self.assertEqual(sorted(info["requested"]), sorted([
            "/art/artist/ar1?w=160", "/art/artist/ar1?w=480", "/art/album/al%2F2?w=160",
            "/art/album/missing1?w=160", "/art/artist/ar2?w=160", "/art/album/al9?w=160",
            "/art/artist/lib1?w=160", "/art/album/lib2?w=160"]))  # the Suggestions slide's artwork too, by default
        self.assertEqual(info["art"], {"found": 7, "missing": 1})
        data = zipfile.ZipFile(out).read("data.js").decode()
        payload = json.loads(re.match(r"window\.REPLAY_STATIC = (.*);\n$", data, re.S).group(1))
        self.assertTrue(payload["art"]["artist:ar1:480"].startswith("data:image/jpeg;base64,"))
        self.assertIn("album:al/2:160", payload["art"])  # keyed by the real key, not the URL-encoded one
        self.assertNotIn("album:missing1:160", payload["art"])

    def payload(self, out):
        data = zipfile.ZipFile(out).read("data.js").decode()
        return data, json.loads(re.match(r"window\.REPLAY_STATIC = (.*);\n$", data, re.S).group(1))

    def test_personal_details_are_removed(self):
        out, _ = self.build()
        data, payload = self.payload(out)
        self.assertNotIn("Secret Name", data)       # the Plex account name is never included
        self.assertNotIn("Europe/London", data)
        self.assertEqual(payload["report"]["meta"]["account"], {"id": 0, "name": ""})
        self.assertEqual(payload["name"], "")       # no name: the recap keeps saying "Your" and "You"
        self.assertEqual(payload["pronouns"], "they")  # neutral unless told otherwise

    def test_suggestions_are_included_by_default(self):
        out, _ = self.build()
        data, payload = self.payload(out)
        self.assertEqual(len(payload["report"]["recommendations"]["unplayed_artists"]), 1)
        self.assertIn("Library Only Artist", data)
        self.assertIn("artist:lib1:160", payload["art"])

    def test_leaving_out_suggestions_removes_the_slide_data_and_artwork(self):
        """Hiding the slide isn't enough: its data and cover art would still be readable in data.js."""
        out, info = self.build(suggestions=False)
        data, payload = self.payload(out)
        self.assertIsNone(payload["report"]["recommendations"])  # the app builds no Suggestions slide without it
        self.assertNotIn("Library Only", data)
        self.assertNotIn("lib1", data)
        self.assertNotIn("lib2", data)
        self.assertEqual([u for u in info["requested"] if "lib" in u], [])  # and the artwork was never even fetched
        self.assertEqual(info["art"], {"found": 5, "missing": 1})
        self.assertEqual(payload["report"]["top"]["artists"][0]["key"], "ar1")  # everything else is still there

    def test_the_names_the_suggestions_option_relies_on_still_exist(self):
        """export.js drops the slide `next-up` and the report field `recommendations`. If either is renamed elsewhere,
        'leave out Suggestions' would quietly stop working and the library details would be published after all."""
        app = (ROOT / "web" / "app.js").read_text()
        self.assertIn('id: "next-up"', app)
        self.assertIn("r.recommendations", app)
        self.assertEqual(len(re.findall(r"\br\.recommendations\b", app)), 1)  # nothing else reads it
        self.assertIn('"recommendations": recs', (ROOT / "replay" / "analytics.py").read_text())
        export = (ROOT / "web" / "export.js").read_text()
        self.assertIn('"next-up"', export)
        self.assertIn("data.recommendations", export)

    def test_a_name_is_used_for_the_viewer_and_nothing_else_leaks(self):
        out, _ = self.build(name="  Mark   <b>Z</b>  ")
        data, payload = self.payload(out)
        self.assertEqual(payload["report"]["meta"]["account"], {"id": 0, "name": ""})  # a typed name is not an account
        self.assertEqual(payload["name"], "Mark <b>Z</b>")  # trimmed, spaces collapsed, kept verbatim for the page to escape
        self.assertNotIn("Secret Name", data)
        index = zipfile.ZipFile(out).read("index.html").decode()
        self.assertIn("<title>Mark &lt;b&gt;Z&lt;/b&gt;&#39;s 2025 in music · RePlay</title>", index)  # escaped in the title
        self.assertNotIn("<b>Z</b>", index)
        for chosen in ("he", "she", "they"):
            self.assertEqual(self.payload(self.build(name="Mark", pronouns=chosen)[0])[1]["pronouns"], chosen)
        self.assertEqual(self.payload(self.build(name="Mark", pronouns="xe")[0])[1]["pronouns"], "they")  # anything else is neutral
        long, _ = self.build(name="x" * 80)
        self.assertEqual(len(self.payload(long)[1]["name"]), 24)

    @unittest.skipUnless(shutil.which("unzip"), "unzip is not installed")
    def test_real_unzip_accepts_it(self):
        out, _ = self.build()
        r = subprocess.run(["unzip", "-t", str(out)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
