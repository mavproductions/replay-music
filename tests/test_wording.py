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


def run(*ops):
    r = subprocess.run(["node", str(ROOT / "tests" / "wording_harness.js"), str(ROOT / "web")],
                       input=json.dumps(list(ops)), capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def speaker(name, voice="name", pronouns="they"):
    return run({"op": "speaker", "name": name, "voice": voice, "pronouns": pronouns})[0]


def said(name, text, voice="name", pronouns="they"):
    return run({"op": "said", "name": name, "text": text, "voice": voice, "pronouns": pronouns})[0]


# (You, you, youO, Your, your, Youre, youve, youhavent, s) for the voices that use a pronoun
PRONOUN_WORDS = {
    "they": ("They", "they", "them", "Their", "their", "They're", "they've", "they haven't", ""),
    "he": ("He", "he", "him", "His", "his", "He's", "he's", "he hasn't", "s"),
    "she": ("She", "she", "her", "Her", "her", "She's", "she's", "she hasn't", "s"),
}
KEYS = ("You", "you", "youO", "Your", "your", "Youre", "youve", "youhavent", "s")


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
    def test_no_name_is_the_ordinary_second_person_in_every_voice(self):
        for voice in ("name", "they", "plain"):
            s = speaker("", voice)
            self.assertFalse(s["named"])
            self.assertEqual((s["You"], s["you"], s["youO"], s["Your"], s["your"], s["Youre"], s["youve"], s["youhavent"], s["s"]),
                             ("You", "you", "you", "Your", "your", "You're", "you've", "you haven't", ""))
            self.assertEqual((s["They"], s["they"], s["them"], s["Their"], s["their"], s["Theyre"], s["theyve"], s["theyhavent"]),
                             ("You", "you", "you", "Your", "your", "You're", "you've", "you haven't"))
            self.assertEqual((s["Sect"], s["YourOrThe"], s["TheirOrThe"]), ("Your", "Your", "Your"))

    def test_name_voice_uses_the_name_with_the_right_grammar(self):
        s = speaker("Mark", "name")
        self.assertEqual((s["You"], s["youO"], s["Your"], s["Youre"], s["youve"], s["youhavent"], s["s"], s["YourOrThe"]),
                         ("Mark", "Mark", "Mark's", "Mark is", "Mark has", "Mark hasn't", "s", "Mark's"))
        self.assertFalse(s["long"])
        self.assertTrue(speaker("Alexandra", "name")["long"])  # needs the smaller cover type

    def test_pronoun_voices_use_the_chosen_pronoun_never_the_name(self):
        for pronouns, words in PRONOUN_WORDS.items():
            for voice in ("they", "plain"):
                sp = speaker("Mark", voice, pronouns)
                self.assertEqual(tuple(sp[k] for k in KEYS), words, (pronouns, voice))
                self.assertNotIn("Mark", json.dumps(sp).replace(sp["Sect"], ""))  # only the stable section caption holds the name
                self.assertFalse(sp["long"])
        self.assertEqual(speaker("Mark", "plain", "he")["YourOrThe"], "The")
        self.assertEqual(speaker("Mark", "they", "he")["YourOrThe"], "His")
        self.assertEqual(speaker("Mark", "they", "she")["YourOrThe"], "Her")

    def test_an_unknown_pronoun_falls_back_to_they(self):
        self.assertEqual(speaker("Mark", "they", "xe")["you"], "they")
        self.assertEqual(speaker("Mark", "they", None)["you"], "they")

    def test_later_mentions_use_the_chosen_pronoun_in_every_voice_and_captions_never_change(self):
        for pronouns, words in PRONOUN_WORDS.items():
            expect = (words[0], words[1], words[2], words[3], words[4], words[5], words[6], words[7], words[8])
            for voice in ("name", "they", "plain"):
                sp = speaker("Mark", voice, pronouns)
                self.assertEqual((sp["They"], sp["they"], sp["them"], sp["Their"], sp["their"], sp["Theyre"], sp["theyve"], sp["theyhavent"], sp["ps"]),
                                 expect, (pronouns, voice))
                self.assertEqual(sp["Sect"], "Mark's")  # the menu groups slides by this, so it can't vary by slide
                self.assertEqual(sp["TheirOrThe"], "The")

    def test_names_are_escaped_for_html(self):
        s = speaker("<img src=x onerror=alert(1)>")
        self.assertNotIn("<", s["Your"])
        self.assertIn("&lt;img", s["Your"])

    def test_voice_rotation_is_fixed_varied_and_starts_with_the_name(self):
        pattern = run({"op": "pattern"})[0]
        self.assertEqual(set(pattern), {"name", "they", "plain"})
        self.assertEqual(pattern[0], "name")  # the cover
        doubled = pattern + pattern  # the cycle repeats, so check across the seam too
        for i in range(len(doubled) - 2):
            self.assertFalse(doubled[i] == doubled[i + 1] == doubled[i + 2], f"three slides in a row in the {doubled[i]} voice")
        self.assertLess(pattern.count("name"), len(pattern) * 0.5 + 1)  # the name isn't on every slide
        voices = run(*({"op": "voice", "name": "Mark", "k": k} for k in range(24)))
        self.assertEqual(voices, (pattern * 2))
        self.assertEqual(voices, run(*({"op": "voice", "name": "Mark", "k": k} for k in range(24))))  # same every time
        self.assertEqual(set(run(*({"op": "voice", "name": "", "k": k} for k in range(24)))), {"you"})  # unnamed: one voice, untouched

    def test_every_sentence_the_server_writes_has_a_version_for_every_voice_and_pronoun(self):
        sentences = server_sentences()
        self.assertGreaterEqual(len(sentences), 14, sentences)  # the scan itself found the copy
        for pronouns in PRONOUN_WORDS:
            for voice in ("name", "they", "plain"):
                out = run(*({"op": "said", "name": "Mark", "text": t, "voice": voice, "pronouns": pronouns} for t in sentences))
                for before, after in zip(sentences, out):
                    where = f"{pronouns}/{voice}: {before!r} -> {after!r}"
                    self.assertNotRegex(after, SECOND_PERSON, "add a named version in web/wording.js. " + where)
                    self.assertNotRegex(after, r"\{\w+\}", where)  # no placeholder left behind
                    if voice == "name":
                        self.assertIn("Mark", after, where)
                    else:
                        self.assertNotIn("Mark", after, where)  # pronouns only
                    if pronouns != "they":  # "he" and "she" recaps must not slip back into "they"
                        about_the_person = after.replace("They are not listening statistics", "")  # "They" there means the suggestions
                        self.assertNotRegex(about_the_person, re.compile(r"\b(they|them|their|they're)\b", re.I), where)

    def test_server_sentences_read_naturally_in_each_voice(self):
        cases = [
            # source, Mark (name voice), he (pronoun voice), she (pronoun voice), they (pronoun voice)
            ("You know what you love and you stick with it.", "Mark knows what he loves and sticks with it.", "He knows what he loves and sticks with it.", "She knows what she loves and sticks with it.", "They know what they love and stick with it."),
            ("When you press play, you're in it for the long haul.", "When Mark presses play, he's in it for the long haul.", "When he presses play, he's in it for the long haul.", "When she presses play, she's in it for the long haul.", "When they press play, they're in it for the long haul."),
            ("Your top 5 artists made up 42% of your plays", "Mark's top 5 artists made up 42% of his plays", "His top 5 artists made up 42% of his plays", "Her top 5 artists made up 42% of her plays", "Their top 5 artists made up 42% of their plays"),
            ("7 artists you'd never played before", "7 artists Mark had never played before", "7 artists he had never played before", "7 artists she had never played before", "7 artists they had never played before"),
            ("No single habit defines you. Your taste goes everywhere.", "No single habit defines Mark. Mark's taste goes everywhere.", "No single habit defines him. His taste goes everywhere.", "No single habit defines her. Her taste goes everywhere.", "No single habit defines them. Their taste goes everywhere."),
            ("Devoted: a small circle of artists took most of your year", "Devoted: a small circle of artists took most of Mark's year", "Devoted: a small circle of artists took most of his year", "Devoted: a small circle of artists took most of her year", "Devoted: a small circle of artists took most of their year"),
            ("You kept hunting for something new.", "Mark kept hunting for something new.", "He kept hunting for something new.", "She kept hunting for something new.", "They kept hunting for something new."),
            ("When a track lands, you play it until it's part of you.", "When a track lands, Mark plays it until it's part of him.", "When a track lands, he plays it until it's part of him.", "When a track lands, she plays it until it's part of her.", "When a track lands, they play it until it's part of them."),
            ("Music is part of how you start the day.", "Music is part of how Mark starts the day.", "Music is part of how he starts the day.", "Music is part of how she starts the day.", "Music is part of how they start the day."),
            ("Saturdays and Sundays are your stage.", "Saturdays and Sundays are Mark's stage.", "Saturdays and Sundays are his stage.", "Saturdays and Sundays are her stage.", "Saturdays and Sundays are their stage."),
            ("brand new to your history", "brand new to Mark's history", "brand new to his history", "brand new to her history", "brand new to their history"),
        ]
        for pronouns, col in (("he", 2), ("she", 3), ("they", 4)):
            out = run(*({"op": "said", "name": "Mark", "text": c[0], "voice": "they", "pronouns": pronouns} for c in cases))
            self.assertEqual(out, [c[col] for c in cases], pronouns)
            plain = run(*({"op": "said", "name": "Mark", "text": c[0], "voice": "plain", "pronouns": pronouns} for c in cases))
            self.assertEqual(plain, out, "plain reads like the pronoun voice for sentences")
        named = run(*({"op": "said", "name": "Mark", "text": c[0], "voice": "name", "pronouns": "he"} for c in cases))
        self.assertEqual(named, [c[1] for c in cases])  # the name voice names him, then says "he"

    def test_a_typed_name_is_left_exactly_as_typed(self):
        self.assertEqual(said("bell hooks", "You kept hunting for something new.", "name", "she"), "bell hooks kept hunting for something new.")

    def test_a_sentence_after_the_names_own_mention_uses_a_pronoun(self):
        """So "Mark explored 3 artists" is followed by "took most of their year", not "Mark's year" again."""
        text = "Devoted: a small circle of artists took most of your year"
        for pronouns, pos in (("they", "their"), ("he", "his"), ("she", "her")):
            for voice in ("name", "they", "plain"):
                out = run({"op": "saidAfter", "name": "Mark", "text": text, "voice": voice, "pronouns": pronouns})[0]
                self.assertEqual(out, f"Devoted: a small circle of artists took most of {pos} year")
        self.assertEqual(run({"op": "saidAfter", "name": "", "text": text, "voice": "name"})[0], text)  # no name: untouched

    def test_other_text_is_never_changed(self):
        keep = ["Your Song", "You Need To Calm Down", "Where Is My Mind?", "'Your Love' got 12 plays", ""]
        for voice in ("name", "they", "plain"):
            self.assertEqual(run(*({"op": "said", "name": "Mark", "text": t, "voice": voice} for t in keep)), keep)  # titles are data
        self.assertEqual(said("", "You kept hunting for something new."), "You kept hunting for something new.")  # no name: untouched

    def test_every_wording_helper_used_in_app_js_exists(self):
        """A misspelt helper would print "undefined" on a slide, so every WHO.xxx in app.js must be a real one."""
        src = (ROOT / "web" / "app.js").read_text()
        used = set(re.findall(r"\bWHO\.(\w+)", src))
        self.assertGreater(len(used), 10, used)
        for who in ("", "Mark"):
            have = set(speaker(who)) | {"said", "saidAfter"}  # functions, so the harness leaves them out
            self.assertEqual(sorted(used - have), [], f"unknown wording helpers in app.js (name {who!r})")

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
