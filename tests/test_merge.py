"""Merging duplicate releases of a song into one track (Settings > Merge duplicate tracks)."""
import json
import sqlite3
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fixtures  # noqa: E402
from test_replay import Base  # noqa: E402
from replay import analytics, config, ingest, settings, store, sync  # noqa: E402


def lib(*rows):
    """rows: (track key, title, artist key, artist name). Returns (tracks, artists) shaped like the database rows."""
    tracks = {k: {"title": t, "artist_key": a, "deleted": 0} for k, t, a, _ in rows}
    artists = {a: {"name": n} for _, _, a, n in rows}
    return tracks, artists


class MergeRules(unittest.TestCase):
    def merged(self, rows, counts=None):
        tracks, artists = lib(*rows)
        return analytics.merge_map(tracks, artists, Counter(counts or {r[0]: 1 for r in rows}))

    def test_lead_artist_and_guest_credit_merge(self):
        m = self.merged([("a", "Lights Burn Dimmer", "x1", "Fred again.."),
                         ("b", "Lights Burn Dimmer", "x2", "Fred again.., Jamie T")], {"a": 5, "b": 9})
        self.assertEqual(m, {"a": "b"})  # the more-played version is kept

    def test_feat_credit_in_title_or_artist_is_ignored(self):
        m = self.merged([("a", "Song (feat. Guest)", "x1", "Lead"), ("b", "Song", "x2", "Lead feat. Guest"),
                         ("c", "Song - Feat. Guest", "x3", "Lead")], {"a": 1, "b": 2, "c": 3})
        self.assertEqual(m, {"a": "c", "b": "c"})

    def test_same_artist_two_releases_merge_and_tie_prefers_fuller_credit(self):
        m = self.merged([("a", "Track", "x1", "Lead"), ("b", "track!", "x2", "Lead, Guest")])
        self.assertEqual(m, {"a": "b"})

    def test_accents_case_and_ampersand_are_ignored(self):
        m = self.merged([("a", "Café & Cream", "x1", "Zoë"), ("b", "Cafe and Cream", "x2", "ZOE")], {"a": 2, "b": 1})
        self.assertEqual(m, {"b": "a"})

    def test_things_that_must_stay_separate(self):
        cases = [
            [("a", "Intro", "x1", "Alpha"), ("b", "Intro", "x2", "Beta")],                 # unrelated artists, same title
            [("a", "Alpha", "x1", "Alpha Beta"), ("b", "Alpha", "x2", "Alphabet")],         # prefix must end on a word
            [("a", "Song", "x1", "Lead"), ("b", "Song (Live)", "x1", "Lead")],              # different version
            [("a", "Song", "x1", "Lead"), ("b", "Song - Remix", "x1", "Lead")],             # remix
            [("a", "Song One", "x1", "Lead"), ("b", "Song Two", "x1", "Lead")],             # different songs
            [("a", "Song", "x1", "Various Artists"), ("b", "Song", "x1", "Various Artists")],
        ]
        for rows in cases:
            tracks, artists = lib(*rows)
            self.assertEqual(analytics.merge_map(tracks, artists, Counter({r[0]: 1 for r in rows}), {"x1"} if "Various" in rows[0][3] else ()), {}, rows)

    def test_three_releases_collapse_to_one(self):
        m = self.merged([("a", "S", "x1", "Lead"), ("b", "S", "x2", "Lead, G"), ("c", "S (feat. G)", "x3", "Lead")],
                        {"a": 1, "b": 7, "c": 3})
        self.assertEqual(m, {"a": "b", "c": "b"})

    def test_missing_records_are_skipped(self):
        tracks, artists = lib(("a", "S", "x1", "Lead"))
        self.assertEqual(analytics.merge_map(tracks, artists, Counter({"a": 1, "gone": 3})), {})


class MergeInReports(Base):
    """A single and its album version, played on different days, as one track in the recap."""

    def setUp(self):
        super().setUp()
        fixtures.build_db_extract(config.EXTRACT_DB)
        ingest.ingest()
        c = store.connect()
        with c:
            c.execute("INSERT INTO artists(key, name) VALUES ('xg', 'Alpha, Guest')")
            c.execute("INSERT INTO albums(key, artist_key, title, year) VALUES ('xb', 'xg', 'The Single', 2026)")
            c.execute("INSERT INTO tracks(key, album_key, artist_key, title, idx, duration_ms) "
                      "VALUES ('xt', 'xb', 'xg', 'Track One (feat. Guest)', 1, 200000)")
            for i in range(3):  # three plays of the single, on three other days
                c.execute("INSERT INTO events(view_id, account_id, ts, track_key, album_key, artist_key, match, duration_ms, "
                          "duration_src, listened_ms, gap_s, flags, dup) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,0)",
                          (900 + i, 1, fixtures.T0 + 86400 * (i + 2), "xt", "xb", "xg", "guid", 200000, "plex", 200000, 9999, ""))
        c.close()

    def report(self, merge):
        settings.save(merge_tracks=merge)
        c = store.connect()
        try:
            return json.loads(analytics.get_or_build(c, 2026, 1, regenerate=True))
        finally:
            c.close()

    def test_off_keeps_two_tracks_on_makes_one(self):
        off = self.report(False)
        names = {t["name"]: t["plays"] for t in off["top"]["tracks"]}
        self.assertEqual(names["Track One"], 2)
        self.assertEqual(names["Track One (feat. Guest)"], 3)
        self.assertEqual(off["quality"]["merged_tracks"], 0)

        on = self.report(True)
        tracks = [t for t in on["top"]["tracks"] if t["name"].startswith("Track One")]
        self.assertEqual(len(tracks), 1)
        self.assertEqual((tracks[0]["name"], tracks[0]["plays"]), ("Track One (feat. Guest)", 5))  # most-played version
        self.assertEqual(on["numbers"]["unique_tracks"], off["numbers"]["unique_tracks"] - 1)
        self.assertEqual(on["quality"]["merged_tracks"], 1)
        self.assertEqual(on["numbers"]["plays"], off["numbers"]["plays"])  # no play is lost or invented

    def test_changing_the_setting_rebuilds_stored_recaps_on_the_next_sync(self):
        settings.save(merge_tracks=False)
        sync.run_sync()  # builds with merging off and records that
        def stored():
            c = store.connect()
            try:
                return json.loads(c.execute("SELECT json FROM reports WHERE year=2026 AND account_id=1").fetchone()[0])
            finally:
                c.close()
        self.assertEqual(stored()["quality"]["merged_tracks"], 0)
        settings.save(merge_tracks=True)
        sync.run_sync()  # nothing new was played, but the setting changed
        self.assertEqual(stored()["quality"]["merged_tracks"], 1)
        settings.save(merge_tracks=False)
        sync.run_sync()
        self.assertEqual(stored()["quality"]["merged_tracks"], 0)


if __name__ == "__main__":
    unittest.main()
