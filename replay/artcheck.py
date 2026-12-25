"""Which artists with plays have no picture, and why. Behind Settings > Artwork check."""
import difflib

from . import artwork
from .ingest import collab_key, norm

REASONS = {
    "track-artist": "Named on the tracks' artist tags, and no artist in your library has this name.",
    "history": "Only seen in your play history: no matching artist in your library.",
    "no-thumb": "Plex has no picture for this artist.",
    "unreadable": "Plex has a picture for this artist, but it couldn't be loaded (Plex unreachable, or the image is missing).",
}


def _has_picture(conn, row):
    """Whether the library says this artist has a picture (without loading it)."""
    if row["thumb"] and row["thumb"].startswith("/"):
        return True
    return artwork.resolve(conn, "artist", row["key"]) is not None


def _similar(conn, name, pictured):
    """Library artists with a picture whose name looks like `name`: the same group written another way, one
    of the same artists, or a near-identical spelling. Best first, at most three."""
    ours = set(collab_key(name).split(" | ")) - {""}
    n = norm(name)
    scored = []
    for key, other in pictured.items():
        theirs = set(collab_key(other).split(" | ")) - {""}
        if collab_key(other) == collab_key(name):
            score = 3.0
        elif ours & theirs and any(len(p) >= 3 for p in ours & theirs):
            score = 2 + len(ours & theirs) / max(len(ours | theirs), 1)
        else:
            ratio = difflib.SequenceMatcher(None, n, norm(other)).ratio()
            score = ratio if ratio >= 0.85 else 0
        if score:
            scored.append((score, other))
    scored.sort(key=lambda s: (-s[0], s[1]))
    return [name for _, name in scored[:3]]


def artists_without_artwork(conn, limit=60, loadable_checks=60):
    """The most-played artists (all accounts) that would show a letter tile, with the reason and look-alike artists."""
    plays = conn.execute(
        "SELECT artist_key, COUNT(*) AS n FROM events WHERE dup=0 AND artist_key IS NOT NULL "
        "GROUP BY artist_key ORDER BY n DESC, artist_key LIMIT 500").fetchall()
    rows = {r["key"]: r for r in conn.execute(
        "SELECT key, name, thumb, hash, source, deleted FROM artists").fetchall()}
    pictured = {k: r["name"] for k, r in rows.items() if r["source"] == "plex" and not r["deleted"] and _has_picture(conn, r)}
    out, checked = [], 0
    for p in plays:
        row = rows.get(p["artist_key"])
        if row is None:
            continue
        reason = None
        if not _has_picture(conn, row):
            reason = row["source"] if row["source"] in ("track-artist", "history") else "no-thumb"
        elif checked < loadable_checks:  # has a picture on record: make sure it really loads (the first few only)
            checked += 1
            if artwork.get(conn, "artist", row["key"], 160) is None:
                reason = "unreadable"
        if reason:
            out.append({"key": row["key"], "name": row["name"], "plays": p["n"], "reason": reason,
                        "why": REASONS[reason], "similar": _similar(conn, row["name"], pictured) if reason != "unreadable" else []})
        if len(out) >= limit:
            break
    return out
