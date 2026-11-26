# This is free and unencumbered software released into the public domain.
# See https://unlicense.org/ for details.

"""Latin-script album and track titles from MusicBrainz pseudo-releases.

Many releases with non-Latin titles have pseudo-releases on MusicBrainz that
give the tracklist in Latin script: either a translation (e.g. English,
"Dream of Glass") or a transliteration (romaji, "Glass no Yume"). These are
far better than automatic romanization, which cannot know how a title is
meant to be read.

The plugin stores the chosen titles in the beets database as the flexible
attributes `album_transl` (albums) and `title_transl` (items), the same names
the built-in mbpseudo plugin uses.

A pseudo-release counts as a translation when its language is one of the
configured `languages`, and as a transliteration when its language is that of
the original release (or unknown). Pseudo-releases in other languages are
ignored. Each title is taken from the most preferred pseudo-release that has
a Latin form of it.
"""

from . import musicbrainz
from .scripts import is_latin

TRANSLATION = "translation"
TRANSLITERATION = "transliteration"


def candidates(release, languages, prefer=TRANSLATION):
    """List a release's Latin-script pseudo-releases, most preferred first.

    `release` is MusicBrainz release data including release relations.
    Returns (kind, language, mbid) tuples.
    """
    original = (release.get("text-representation") or {}).get("language")
    found = []
    for rel in release.get("relations", []):
        if (
            rel.get("type") != "transl-tracklisting"
            or rel.get("direction") != "forward"
            or "release" not in rel
        ):
            continue
        pseudo = rel["release"]
        rep = pseudo.get("text-representation") or {}
        if rep.get("script") != "Latn":
            continue
        language = rep.get("language")
        if language in languages:
            kind, rank = TRANSLATION, languages.index(language)
        elif language is None or original is None or language == original:
            kind, rank = TRANSLITERATION, 0
        else:
            continue
        found.append((kind != prefer, rank, kind, language, pseudo["id"]))
    found.sort()
    return [(kind, language, mbid) for _, _, kind, language, mbid in found]


def _positions(release):
    """Map (disc, track) positions of a release to its tracks."""
    return {
        (medium.get("position"), track.get("position")): track
        for medium in release.get("media", [])
        for track in medium.get("tracks", [])
    }


def _recordings(positions):
    """Map recording IDs that occur once among a release's tracks to their
    positions.
    """
    counts = {}
    for position, track in positions.items():
        recording = (track.get("recording") or {}).get("id")
        if recording:
            counts.setdefault(recording, []).append(position)
    return {rec: found[0] for rec, found in counts.items() if len(found) == 1}


def _matched_positions(official, pseudo):
    """Map a pseudo-release's tracks to the positions of the official
    release's tracks they match.

    Tracks match by recording where they can: pseudo-releases on MusicBrainz
    sometimes list tracks in a different order (e.g. two tracks swapped).
    Otherwise, by position.
    """
    tracks = _positions(pseudo)
    official_recordings = _recordings(official)
    pseudo_recordings = _recordings(tracks)
    matched = {}
    by_position = []
    for position, track in tracks.items():
        recording = (track.get("recording") or {}).get("id")
        if recording in pseudo_recordings and recording in official_recordings:
            matched[official_recordings[recording]] = track
        else:
            by_position.append((position, track))
    for position, track in by_position:
        matched.setdefault(position, track)
    return matched


def lookup(mbid, languages, prefer=TRANSLATION):
    """Find Latin titles for a release from its pseudo-releases.

    Returns None if the release has no suitable pseudo-release, or a dict:

    - `release`, `kind`, `language`: the most preferred pseudo-release.
    - `album`: the Latin album title, or None.
    - `tracks`: Latin titles keyed by the original release's track IDs.
    - `positions`: the same, keyed by (disc, track) number.
    - `discs`: Latin disc titles, keyed by disc number.
    """
    release = musicbrainz.get("release", mbid, inc="release-rels recordings")
    return resolve(
        release,
        lambda pseudo_id: musicbrainz.get("release", pseudo_id, inc="recordings"),
        languages,
        prefer,
    )


def resolve(release, fetch, languages, prefer=TRANSLATION):
    """Like lookup(), given the release data and a function to fetch others."""
    choices = candidates(release, languages, prefer)
    if not choices:
        return None

    official = _positions(release)
    official_discs = _disc_titles(release)
    album = None
    positions = {}
    discs = {}
    for _, _, pseudo_id in choices:
        pseudo = fetch(pseudo_id)
        if album is None and is_latin(pseudo.get("title") or ""):
            album = pseudo["title"]
        for position, track in _matched_positions(official, pseudo).items():
            title = track.get("title")
            if position not in positions and title and is_latin(title):
                positions[position] = title
        for disc, title in _disc_titles(pseudo).items():
            if disc not in discs and is_latin(title):
                discs[disc] = title
        if (
            album
            and len(positions) >= len(official)
            and len(discs) >= len(official_discs)
        ):
            break  # Everything found; skip less preferred pseudo-releases.

    kind, language, pseudo_id = choices[0]
    return {
        "release": pseudo_id,
        "kind": kind,
        "language": language,
        "album": album,
        "tracks": {
            official[pos]["id"]: title
            for pos, title in positions.items()
            if pos in official
        },
        "positions": positions,
        "discs": discs,
    }


def _disc_titles(release):
    """Map disc numbers of a release to their titles, where they have one."""
    return {
        medium.get("position"): medium["title"]
        for medium in release.get("media", [])
        if medium.get("title")
    }


def track_title(result, item):
    """The Latin title for an item from a lookup() result, or None."""
    trackid = item.get("mb_releasetrackid")
    if trackid and trackid in result["tracks"]:
        return result["tracks"][trackid]
    return result["positions"].get((item.get("disc") or 1, item.get("track")))


def disc_title(result, item):
    """The Latin disc title for an item from a lookup() result, or None."""
    return result.get("discs", {}).get(item.get("disc") or 1)
