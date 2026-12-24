"""Hiding genre tags that just say "Other" (Settings > Hide "Other" genre tags)."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fixtures  # noqa: E402
from test_replay import Base  # noqa: E402
from replay import analytics, config, ingest, settings, store, sync  # noqa: E402


class OtherTagDetection(unittest.TestCase):
    def test_every_form_of_other_is_recognised(self):
        forms = ["Other", "other", "OTHER", "[Other]", "(other)", "{OTHER}", "<other>", "O.T.H.E.R", "o.t.h.e.r.", "O T H E R",
                 "o-t-h-e-r", "_other_", "  other  ", "Others", "OTHERS", "Öther", "ＯＴＨＥＲ", "other\u200b", "[ O.T.H.E.R ]", "'Other'"]
        for form in forms:
            self.assertTrue(analytics.is_other_genre(form), repr(form))

    def test_real_genres_that_merely_contain_the_word_are_kept(self):
        for name in ["Otherworldly", "Another", "Brother", "Bother", "Mother Earth", "Other Rock", "Hip-Hop/Other", "Rock",
                     "Electronic", "Trance", "Alternative", "R&B", "", "Brother Rock", "Otherside"]:
            self.assertFalse(analytics.is_other_genre(name), repr(name))

    def test_splitting_tags_with_and_without_hiding(self):
        value = "Rock|[Other]|Jazz|O.T.H.E.R| Pop "
        self.assertEqual(analytics._split_genres(value), ["Rock", "[Other]", "Jazz", "O.T.H.E.R", "Pop"])  # off: as stored
        self.assertEqual(analytics._split_genres(value, True), ["Rock", "Jazz", "Pop"])
        self.assertEqual(analytics._split_genres("Other|[other]", True), [])
        self.assertEqual(analytics._split_genres(None, True), [])
        self.assertEqual(analytics._split_genres("", True), [])


class OtherTagsInReports(Base):
    """Four artists whose files carry different kinds of "Other" tags, played often enough for a genre slide."""

    def setUp(self):
        super().setUp()
        fixtures.build_db_extract(config.EXTRACT_DB)
        ingest.ingest()
        c = store.connect()
        vid = [500000]

        def play(track, album, artist, days):
            for d in range(days):
                vid[0] += 1
                c.execute("INSERT INTO events(view_id, account_id, ts, track_key, album_key, artist_key, match, duration_ms, "
                          "duration_src, listened_ms, gap_s, flags, dup) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,0)",
                          (vid[0], 1, fixtures.T0 + 3600 * vid[0] % 40000000 + d * 86400, track, album, artist, "guid",
                           200000, "plex", 200000, 9999, ""))

        with c:
            # (key, artist genres, album genres): the first two mix a real tag with an Other tag, the third has only Other tags
            # but its album is tagged, the fourth has only Other tags and nothing to fall back on, the fifth is a plain tag.
            for key, artist_genres, album_genres in [("gx1", "Rock|[Other]", ""), ("gx2", "O.T.H.E.R", "Jazz"),
                                                      ("gx3", "Other|others", ""), ("gx4", "Pop", "")]:
                c.execute("INSERT INTO artists(key, name, genres) VALUES (?,?,?)", (key, key.upper(), artist_genres))
                c.execute("INSERT INTO albums(key, artist_key, title, year, genres) VALUES (?,?,?,?,?)",
                          (f"{key}b", key, f"{key} album", 2020, album_genres))
                c.execute("INSERT INTO tracks(key, album_key, artist_key, title, idx, duration_ms, genre) VALUES (?,?,?,?,?,?,?)",
                          (f"{key}t", f"{key}b", key, f"{key} song", 1, 200000, ""))
            play("gx1t", "gx1b", "gx1", 12)   # Rock 1/2 + Other 1/2 per play when Other is counted, Rock 1 when hidden
            play("gx2t", "gx2b", "gx2", 10)   # Other when counted, Jazz (the album's tag) when hidden
            play("gx3t", "gx3b", "gx3", 6)    # Other when counted, no genre at all when hidden
            play("gx4t", "gx4b", "gx4", 4)    # Pop either way
            # a library artist nobody has played, with an Other tag, for the suggestions
            c.execute("INSERT INTO artists(key, name, genres) VALUES ('gu', 'Unplayed', 'Rock|[Other]')")
            c.execute("INSERT INTO albums(key, artist_key, title, year, genres) VALUES ('gub', 'gu', 'U album', 2020, '')")
            for i in range(5):
                c.execute("INSERT INTO tracks(key, album_key, artist_key, title, idx, duration_ms, genre) VALUES (?,?,?,?,?,?,?)",
                          (f"gut{i}", "gub", "gu", f"u song {i}", i + 1, 200000, ""))
            c.execute("DELETE FROM reports")
        c.close()

    def report(self, hide):
        settings.save(hide_other_genre=hide)
        c = store.connect()
        try:
            return json.loads(analytics.get_or_build(c, 2026, 1, regenerate=True))
        finally:
            c.close()

    def names(self, report):
        return [g["name"] for g in report["identity"]["genres"]["top"]]

    def test_off_counts_other_tags_like_any_genre(self):
        off = self.report(False)
        names = self.names(off)
        self.assertIn("[Other]", names)  # the first genres to list are the real ones, the tags as stored
        self.assertTrue(any(analytics.is_other_genre(n) for n in names), names)

    def test_on_removes_every_form_of_other_and_falls_back_to_the_album(self):
        off, on = self.report(False), self.report(True)
        names = self.names(on)
        self.assertEqual([n for n in names if analytics.is_other_genre(n)], [], names)
        self.assertIn("Rock", names)
        self.assertIn("Jazz", names)   # artist tagged only "O.T.H.E.R", so its album's tag is used
        self.assertIn("Pop", names)
        # plays that only ever had Other tags (gx3, with nothing to fall back on) now count as having no genre
        self.assertLess(on["identity"]["genres"]["coverage"], off["identity"]["genres"]["coverage"])

    def test_the_shares_still_add_up_to_everything_that_has_a_genre(self):
        for hide in (False, True):
            top = self.report(hide)["identity"]["genres"]["top"]
            self.assertLess(len(top), 10, "the test data should not need the top-10 cut")
            self.assertAlmostEqual(sum(g["share"] for g in top), 100.0, delta=0.6, msg=f"hide={hide}")

    def test_suggestions_do_not_mention_other_tags_when_hidden(self):
        on = self.report(True)
        for key in ("unplayed_artists",):
            for item in (on["recommendations"] or {}).get(key, []):
                self.assertEqual([g for g in item["genres"] if analytics.is_other_genre(g)], [], item)

    def test_changing_the_setting_rebuilds_stored_recaps_on_the_next_sync(self):
        def stored():
            c = store.connect()
            try:
                return json.loads(c.execute("SELECT json FROM reports WHERE year=2026 AND account_id=1").fetchone()[0])
            finally:
                c.close()
        settings.save(hide_other_genre=False)
        sync.run_sync()  # builds with Other tags counted and remembers that
        self.assertTrue(any(analytics.is_other_genre(n) for n in self.names(stored())))
        settings.save(hide_other_genre=True)
        sync.run_sync()  # nothing new was played, but the setting changed
        self.assertEqual([n for n in self.names(stored()) if analytics.is_other_genre(n)], [])
        settings.save(hide_other_genre=False)
        sync.run_sync()
        self.assertTrue(any(analytics.is_other_genre(n) for n in self.names(stored())))


if __name__ == "__main__":
    unittest.main()
