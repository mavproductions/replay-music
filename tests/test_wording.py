"""Addressing the viewer by name ("Mark's 2026") instead of "you" in an exported website."""
import ast
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECOND_PERSON = re.compile(r"\b(you|your|yours|yourself|you're|you've|you'd|you'll)\b", re.I)


def run_wording(names, said):
    r = subprocess.run(["node", str(ROOT / "tests" / "wording_harness.js"), str(ROOT / "web")],
                       input=json.dumps({"names": names, "said": said}), capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def server_sentences():
    """Every second-person sentence the report generator can write (f-string holes become a number)."""
    tree = ast.parse((ROOT / "replay" / "analytics.py").read_text())
    docstrings = {id(n.body[0].value) for n in ast.walk(tree)
                  if isinstance(n, (ast.FunctionDef, ast.Module)) and n.body and isinstance(n.body[0], ast.Expr)
                  and isinstance(getattr(n.body[0], "value", None), ast.Constant)}
    fragments = {id(v) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for v in n.values}  # judged as a whole below
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings | fragments:
            out.add(n.value)
        elif isinstance(n, ast.JoinedStr):
            out.add("".join(p.value if isinstance(p, ast.Constant) else "12" for p in n.values))
    return sorted(t for t in out if SECOND_PERSON.search(t))


@unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
class WordingTests(unittest.TestCase):
    def test_no_name_is_the_ordinary_second_person(self):
        s = run_wording([""], [])["speakers"][0]
        self.assertEqual((s["You"], s["you"], s["Your"], s["your"], s["Youre"], s["youve"], s["youhavent"], s["s"]),
                         ("You", "you", "Your", "your", "You're", "you've", "you haven't", ""))
        self.assertFalse(s["named"])

    def test_a_name_replaces_you_with_the_right_grammar(self):
        s = run_wording(["Mark"], [])["speakers"][0]
        self.assertEqual((s["You"], s["Your"], s["your"], s["Youre"], s["youve"], s["youhavent"], s["s"]),
                         ("Mark", "Mark's", "Mark's", "Mark is", "Mark has", "Mark hasn't", "s"))
        self.assertFalse(s["long"])
        self.assertTrue(run_wording(["Alexandra"], [])["speakers"][0]["long"])  # needs the smaller cover type

    def test_names_are_escaped_for_html(self):
        s = run_wording(['<img src=x onerror=alert(1)>'], [])["speakers"][0]
        self.assertNotIn("<", s["Your"])
        self.assertIn("&lt;img", s["Your"])

    def test_every_sentence_the_server_writes_has_a_named_version(self):
        sentences = server_sentences()
        self.assertGreaterEqual(len(sentences), 14, sentences)  # the scan itself found the copy
        res = run_wording(["Mark"], [["Mark", t] for t in sentences])["said"]
        for before, after in zip(sentences, res):
            self.assertNotRegex(after, SECOND_PERSON, f"add a named version in web/wording.js for: {before!r}")
            self.assertIn("Mark", after, before)

    def test_server_sentences_read_naturally(self):
        pairs = [
            ("You know what you love and you stick with it.", "Mark knows what they love and sticks with it."),
            ("When you press play, you're in it for the long haul.", "When Mark presses play, they're in it for the long haul."),
            ("Your top 5 artists made up 42% of your plays", "Mark's top 5 artists made up 42% of their plays"),
            ("7 artists you'd never played before", "7 artists Mark had never played before"),
            ("No single habit defines you. Your taste goes everywhere.", "No single habit defines Mark. Mark's taste goes everywhere."),
            ("Devoted: a small circle of artists took most of your year", "Devoted: a small circle of artists took most of Mark's year"),
        ]
        res = run_wording(["Mark"], [["Mark", a] for a, _ in pairs])["said"]
        self.assertEqual(res, [b for _, b in pairs])

    def test_other_text_is_never_changed(self):
        keep = ["Your Song", "You Need To Calm Down", "Where Is My Mind?", "'Your Love' got 12 plays", ""]
        self.assertEqual(run_wording(["Mark"], [["Mark", t] for t in keep])["said"], keep)  # track titles are data
        self.assertEqual(run_wording([""], [["", "You kept hunting for something new."]])["said"],
                         ["You kept hunting for something new."])  # without a name nothing changes

    def test_the_helper_is_not_shadowed_inside_the_slide_builders(self):
        """buildSlides keeps its slides in a local called S, which once hid a helper of the same name."""
        src = (ROOT / "web" / "app.js").read_text()
        self.assertEqual(len(re.findall(r"\b(?:const|let|var|function)\s+WHO\b", src)), 1)
        self.assertNotRegex(src, r"\$\{S\.(?:You|you|Your|your|Youre|youve|youhavent|s|long)\b")

    def test_slide_copy_never_says_you_without_the_helpers(self):
        """Wording in the slide builders must go through WHO.You / WHO.your... so a named recap can't leak "you"."""
        src = (ROOT / "web" / "app.js").read_text()
        region = src[src.index("function buildSlides(r) {"): src.index("/* ---------------- player ---------------- */")]
        stripped = re.sub(r"\$\{WHO\.\w+\}", "", region)
        stripped = re.sub(r"//[^\n]*", "", stripped)  # comments
        found = [stripped[max(0, m.start() - 30): m.end() + 30].replace("\n", " ") for m in SECOND_PERSON.finditer(stripped)]
        self.assertEqual(found, [], "use the S helpers from web/wording.js for wording aimed at the reader")


if __name__ == "__main__":
    unittest.main()
