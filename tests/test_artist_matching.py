"""Credits like "Porter Robinson, Madeon" finding the library artist (and its artwork), however the duo is written."""
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fixtures  # noqa: E402
from test_replay import Base  # noqa: E402
from replay import artcheck, config, ingest, settings, store  # noqa: E402


class CollabKey(unittest.TestCase):
    def test_the_same_artists_written_differently_share_a_key(self):
        same = ["Porter Robinson, Madeon", "Porter Robinson & Madeon", "Madeon, Porter Robinson", "porter robinson and madeon",
                "Porter Robinson x Madeon", "Porter Robinson × Madeon", "Porter Robinson + Madeon", "Porter Robinson feat. Madeon",
                "Porter Robinson (feat. Madeon)", "Porter Robinson [ft. Madeon]", "Porter Robinson; Madeon", "Porter Robinson / Madeon",
                "Porter Robinson vs. Madeon", "PORTER ROBINSON,MADEON", "Porter  Robinson ,  Madeon"]
        keys = {ingest.collab_key(n) for n in same}
        self.assertEqual(len(keys), 1, keys)

    def test_different_artists_do_not_share_a_key(self):
        keys = [ingest.collab_key(n) for n in ["Porter Robinson", "Madeon", "Porter Robinson, Madeon", "Seven Lions, Jason Ross",
                                                "Porter Robinson, Jason Ross", "Malcolm X", "Malcolm", "Alpha, Beta", "Alpha"]]
        self.assertEqual(len(set(keys)), len(keys))

    def test_a_single_name_is_just_its_normal_form(self):
        for name in ["Madeon", "Zoë", "AC/DC", "Sigur Rós"]:
            self.assertTrue(ingest.collab_key(name))
        self.assertEqual(ingest.collab_key("Madeon"), ingest.norm("Madeon"))
        self.assertEqual(ingest.collab_key(""), "")
        self.assertEqual(ingest.collab_key(None), "")


class LibraryBuilder(Base):
    """Builds a small Plex library for the tests below (it has no tests of its own)."""

    def library(self, duo_name, credit, extra=()):
        """A library with the duo as an artist with its own picture, and one played track credited to `credit`."""
        for stale in (config.EXTRACT_DB, config.APP_DB):  # a fresh library each time this is called in one test
            stale.unlink(missing_ok=True)
        fixtures.build_db_extract(config.EXTRACT_DB)
        db = sqlite3.connect(config.EXTRACT_DB)
        with db:
            db.execute("INSERT INTO items(id,type,parent_id,guid,title,thumb,hash) VALUES (900,8,NULL,'plex://artist/900',?,"
                       "'/library/metadata/900/thumb/1700000000','abcd1234')", (duo_name,))
            db.execute("INSERT INTO items(id,type,parent_id,guid,title) VALUES (901,8,NULL,'plex://artist/901','Porter Robinson')")
            db.execute("INSERT INTO items(id,type,parent_id,guid,title,year) VALUES (910,9,901,'plex://album/910','Shelter',2016)")
            db.execute("INSERT INTO items(id,type,parent_id,guid,title,idx,original_title) VALUES (920,10,910,'plex://track/920','Shelter',1,?)", (credit,))
            db.execute("INSERT INTO durations VALUES (920,200000)")
            db.execute("INSERT INTO views(id,account_id,guid,library_section_id,grandparent_title,parent_title,title,viewed_at) "
                       "VALUES (990,1,'plex://track/920',7,'Porter Robinson','Shelter','Shelter',?)", (fixtures.T0 + 5000,))
            for sql, args in extra:
                db.execute(sql, args)
        db.close()
        settings.save(credit_mode="track")  # credit each track to the artist named on the track
        ingest.ingest(rebuild=True)
        c = store.connect()
        try:
            return c.execute("SELECT t.artist_key, a.name, a.thumb, a.source FROM tracks t LEFT JOIN artists a ON a.key=t.artist_key "
                             "WHERE t.key='t920'").fetchone()
        finally:
            c.close()


class CollabCredits(LibraryBuilder):
    """Track-artist credit mode: a track credited "A, B" on an album by "A", with a library artist for the duo."""

    def test_the_credit_finds_the_duo_even_when_plex_writes_it_with_an_ampersand(self):
        for duo, credit in [("Porter Robinson & Madeon", "Porter Robinson, Madeon"),
                            ("Porter Robinson, Madeon", "Porter Robinson & Madeon"),
                            ("Madeon & Porter Robinson", "Porter Robinson, Madeon"),
                            ("Porter Robinson x Madeon", "Porter Robinson, Madeon"),
                            ("Porter Robinson and Madeon", "Porter Robinson, Madeon")]:
            row = self.library(duo, credit)
            self.assertEqual(row["artist_key"], "a900", f"{credit!r} should find the library artist {duo!r}")
            self.assertEqual(row["thumb"], "/library/metadata/900/thumb/1700000000")  # so its picture is used
            self.assertEqual(row["name"], duo)

    def test_recaps_are_rebuilt_once_for_the_modes_that_use_track_credits(self):
        self.library("Porter Robinson & Madeon", "Porter Robinson, Madeon")
        c = store.connect()
        try:
            self.assertEqual(store.get_meta(c, "credit_mode"), f"track-m{ingest.MATCH_RULES}")
            with c:
                store.set_meta(c, "credit_mode", "track")  # what an install made before this rule would have stored
        finally:
            c.close()
        self.assertTrue(ingest.ingest()["attribution_changed"])   # so the next sync rebuilds the recaps...
        self.assertFalse(ingest.ingest()["attribution_changed"])  # ...once
        settings.save(credit_mode="album")
        self.assertTrue(ingest.ingest()["attribution_changed"])   # switching mode still does, as before
        self.assertFalse(ingest.ingest()["attribution_changed"])
        c = store.connect()
        try:
            self.assertEqual(store.get_meta(c, "credit_mode"), "album")  # album mode is not affected by matching rules
        finally:
            c.close()

    def test_an_exact_match_is_still_preferred(self):
        row = self.library("Porter Robinson, Madeon", "Porter Robinson, Madeon", extra=[
            ("INSERT INTO items(id,type,parent_id,guid,title,thumb,hash) VALUES (905,8,NULL,'plex://artist/905','Porter Robinson & Madeon',"
             "'/library/metadata/905/thumb/1','ffff0000')", ())])
        self.assertEqual(row["artist_key"], "a900")  # the identically named one, not the "&" look-alike

    def test_unrelated_artists_are_not_merged(self):
        row = self.library("Porter Robinson", "Porter Robinson, Madeon")  # a library artist for just one of the two
        self.assertEqual(row["source"], "track-artist")  # still its own, name-only artist: not the solo artist's
        self.assertTrue(row["artist_key"].startswith("n:"))
        self.assertIsNone(row["thumb"])

    def test_a_credit_with_no_library_artist_stays_name_only(self):
        row = self.library("Someone Else Entirely", "Seven Lions, Jason Ross")
        self.assertEqual(row["name"], "Seven Lions, Jason Ross")
        self.assertTrue(row["artist_key"].startswith("n:"))


class ArtworkCheck(LibraryBuilder):
    """Settings > Artwork check: who has no picture, and why."""

    def checked(self):
        c = store.connect()
        try:
            return {a["name"]: a for a in artcheck.artists_without_artwork(c)}
        finally:
            c.close()

    def played_extras(self):
        """Also play something credited to the album artist, and a track by the artist that has a picture on record."""
        add = [("INSERT INTO items(id,type,parent_id,guid,title,idx) VALUES (921,10,910,'plex://track/921','Sad Machine',2)", ()),
               ("INSERT INTO durations VALUES (921,200000)", ()),
               ("INSERT INTO views(id,account_id,guid,library_section_id,grandparent_title,parent_title,title,viewed_at) "
                "VALUES (991,1,'plex://track/921',7,'Porter Robinson','Shelter','Sad Machine',?)", (fixtures.T0 + 6000,)),
               ("INSERT INTO items(id,type,parent_id,guid,title,year) VALUES (911,9,900,'plex://album/911','Another',2020)", ()),
               ("INSERT INTO items(id,type,parent_id,guid,title,idx) VALUES (922,10,911,'plex://track/922','Tune',1)", ()),
               ("INSERT INTO durations VALUES (922,200000)", ()),
               ("INSERT INTO views(id,account_id,guid,library_section_id,grandparent_title,parent_title,title,viewed_at) "
                "VALUES (992,1,'plex://track/922',7,'Madeon','Another','Tune',?)", (fixtures.T0 + 7000,))]
        return add

    def test_each_artist_without_a_picture_gets_a_reason(self):
        # "Madeon" is in the library with a picture on record; "Porter Robinson" has none; the duo credit matches no one
        self.library("Madeon", "Porter Robinson, Madeon", extra=self.played_extras())
        found = self.checked()
        duo = found["Porter Robinson, Madeon"]
        self.assertEqual(duo["reason"], "track-artist")
        self.assertIn("no artist in your library has this name", duo["why"])
        self.assertEqual(duo["similar"], ["Madeon"])  # the library artist that shares a name with the duo
        self.assertEqual(found["Porter Robinson"]["reason"], "no-thumb")
        self.assertEqual(found["Porter Robinson"]["why"], "Plex has no picture for this artist.")
        self.assertEqual(found["Madeon"]["reason"], "unreadable")  # a picture is on record but Plex can't supply it here
        self.assertEqual(found["Madeon"]["similar"], [])

    def test_a_duo_written_another_way_is_no_longer_reported(self):
        self.library("Porter Robinson & Madeon", "Porter Robinson, Madeon", extra=self.played_extras())
        found = self.checked()
        self.assertNotIn("Porter Robinson, Madeon", found)       # it found the library artist, so it has that picture
        self.assertEqual(found["Porter Robinson & Madeon"]["reason"], "unreadable")  # (and the test has no Plex to load it from)

    def test_most_played_first_and_the_list_is_capped(self):
        self.library("Madeon", "Porter Robinson, Madeon", extra=self.played_extras())
        c = store.connect()
        try:
            names = [a["name"] for a in artcheck.artists_without_artwork(c)]
            self.assertEqual(len(artcheck.artists_without_artwork(c, limit=1)), 1)
        finally:
            c.close()
        self.assertEqual(len(names), len(set(names)))


if __name__ == "__main__":
    unittest.main()
