# This is free and unencumbered software released into the public domain.
# See https://unlicense.org/ for details.

import os
import shutil
from pathlib import Path
from typing import ClassVar

import pytest
from beets.library import Item
from beets.test.helper import PluginTestHelper
from mediafile import MediaFile

from beetsplug.romanize import aliases, fields, tags

RSRC = Path(__file__).parent / "rsrc"
FORMATS = sorted(p.name for p in RSRC.iterdir())  # min.mp3, min.flac...

NAMES = {"矢井田瞳": "Hitomi Yaida", "梶浦由記": "Yuki Kajiura"}


@pytest.fixture(autouse=True)
def names(monkeypatch):
    monkeypatch.setattr(aliases, "_names", dict(NAMES))


@pytest.fixture(autouse=True)
def restore_mediafile():
    yield
    tags.read_originals(False)


class TestTagMode(PluginTestHelper):
    plugin: ClassVar[str] = "romanize"

    def tag_mode(self, enabled):
        self.config["romanize"]["tags"] = enabled
        self.unload_plugins()
        self.load_plugins()
        aliases._names = dict(NAMES)  # Loading the plugin resets them.

    def _item(self, fixture="min.mp3"):
        path = self.temp_path / f"track-{fixture}"
        shutil.copy(RSRC / fixture, path)
        item = Item.from_path(path)
        item.update(
            {
                "title": "硝子の夢",
                "title_transl": "Glass no Yume",  # as if from a pseudo-release
                "artist": "矢井田瞳",
                "album": "Blue Flow",
                "composers": ["梶浦由記", "Nobuo Uematsu"],
            }
        )
        self.lib.add(item)
        return item

    @staticmethod
    def _raw(item):
        """The file's tags as stored, ignoring *_ORIGINAL tags."""
        mediafile = MediaFile(item.path)
        return {
            key: tags.read_raw(mediafile, key)
            for key in ("title", "artist", "album", "composers")
        } | {
            key: getattr(mediafile, key)
            for key in ("title_original", "artist_original", "album_original")
        }

    @pytest.mark.parametrize("fixture", FORMATS)
    def test_write(self, fixture):
        self.tag_mode(True)
        item = self._item(fixture)
        item.write()
        assert self._raw(item) == {
            "title": "Glass no Yume",
            "artist": "Hitomi Yaida",
            "album": "Blue Flow",
            "composers": ["Yuki Kajiura", "Nobuo Uematsu"],
            "title_original": "硝子の夢",
            "artist_original": "矢井田瞳",
            "album_original": None,  # Already Latin.
        }
        assert MediaFile(item.path).composers_original == ["梶浦由記", "Nobuo Uematsu"]

        # beets reads the originals back.
        clean = Item.from_path(item.path)
        assert clean.title == "硝子の夢"
        assert clean.artist == "矢井田瞳"
        assert clean.composers == ["梶浦由記", "Nobuo Uematsu"]
        assert "title_original" not in clean

    def test_beet_write_sees_no_changes(self):
        self.tag_mode(True)
        item = self._item()
        item.try_sync(write=True, move=False)
        mtime = os.stat(item.path).st_mtime_ns
        self.run_command("write")
        assert os.stat(item.path).st_mtime_ns == mtime

    def test_beet_update_keeps_originals(self):
        self.tag_mode(True)
        item = self._item()
        item.try_sync(write=True, move=False)
        # As if the file were changed by another program.
        os.utime(item.path, (item.mtime + 10, item.mtime + 10))
        self.run_command("update")
        item.load()
        assert item.title == "硝子の夢"
        assert item.composers == ["梶浦由記", "Nobuo Uematsu"]

    def test_tag_mode_off_restores_originals(self):
        self.tag_mode(True)
        item = self._item()
        item.try_sync(write=True, move=False)
        self.tag_mode(False)

        # beets still reads the originals: `beet update` keeps them.
        os.utime(item.path, (item.mtime + 10, item.mtime + 10))
        self.run_command("update")
        item.load()
        assert item.title == "硝子の夢"
        assert item.composers == ["梶浦由記", "Nobuo Uematsu"]

        self.run_command("romanize", "-p")
        assert self._raw(item)["title"] == "Glass no Yume"  # Pretend: unchanged.
        self.run_command("romanize")
        raw = self._raw(item)
        assert raw["title"] == "硝子の夢"
        assert raw["composers"] == ["梶浦由記", "Nobuo Uematsu"]
        assert raw["title_original"] is None
        assert raw["artist_original"] is None
        item.load()
        assert item.mtime == item.current_mtime()

    def test_tag_mode_off_writing_restores_originals(self):
        self.tag_mode(True)
        item = self._item()
        item.try_sync(write=True, move=False)
        self.tag_mode(False)
        item.write()  # As `beet write` does for a file with other changes.
        raw = self._raw(item)
        assert raw["title"] == "硝子の夢"
        assert raw["title_original"] is None

    def test_sync(self, caplog):
        item = self._item()
        item.try_sync(write=True, move=False)  # Written without tag mode.
        self.tag_mode(True)
        # NB: Not caplog.at_level(logger=...): beets requires plugin loggers
        # to have no level of their own when it calls their listeners.
        self.run_command("romanize", "-p")
        assert self._raw(item)["title"] == "硝子の夢"  # Pretend: unchanged.
        self.run_command("romanize")
        assert self._raw(item)["title"] == "Glass no Yume"
        self.run_command("romanize")
        assert [m for m in caplog.messages if "files." in m] == [
            "Would write 1 files.",
            "Wrote 1 files.",
            "Wrote 0 files.",
        ]

        # A changed override changes what tag mode writes.
        self.config["romanize"]["overrides"] = {"硝子の夢": "Glass Dream"}
        self.tag_mode(True)
        self.run_command("romanize")
        assert self._raw(item)["title"] == "Glass Dream"

    def test_sync_leaves_other_tags_alone(self):
        item = self._item()
        item.try_sync(write=True, move=False)  # Written without tag mode.
        # Tags in the file that the database lacks.
        mediafile = MediaFile(item.path)
        mediafile.isrc = "JPTO00400959"
        mediafile.artists = ["矢井田瞳"]
        mediafile.save()
        self.tag_mode(True)
        self.run_command("romanize")
        mediafile = MediaFile(item.path)
        assert mediafile.isrc == "JPTO00400959"
        assert tags.read_raw(mediafile, "title") == "Glass no Yume"
        # A value only in the file is romanized, not removed.
        assert tags.read_raw(mediafile, "artists") == ["Hitomi Yaida"]
        assert mediafile.artists_original == ["矢井田瞳"]
        item.load()
        assert item.mtime == item.current_mtime()

        # Fields with nothing to romanize are left alone, even if the
        # database differs.
        item.composers = ["Erez Aizen", "Amit Duvdevani"]
        item.store()
        mediafile = MediaFile(item.path)
        mediafile.composers = ["Erez Aizen, Amit Duvdevani"]
        mediafile.composers_original = None
        mediafile.save()
        diffs = tags.differences(item, enabled=True)
        assert "composers" not in diffs and "composers_original" not in diffs
        # But a Latin form written before is restored, if no longer wanted.
        mediafile.composers_original = ["Erez Aizen, Amit Duvdevani"]
        mediafile.save()
        assert tags.differences(item, enabled=True)["composers"] == (
            ["Erez Aizen, Amit Duvdevani"],
            ["Erez Aizen", "Amit Duvdevani"],
        )

        # Syncing without tag mode restores the file's own value too.
        self.tag_mode(False)
        tags.sync(item, enabled=False)
        mediafile = MediaFile(item.path)
        assert tags.read_raw(mediafile, "artists") == ["矢井田瞳"]
        assert mediafile.artists_original is None


def test_write_tags_romanizes_other_values():
    # A value from another plugin (not the item's) is romanized as it is.
    item = {"title": "硝子の夢", "title_transl": "Glass no Yume"}
    written = {"title": "愛のカケラ"}
    tags.write_tags(item, written, enabled=True)
    assert written == {"title": "Ai no kakera", "title_original": "愛のカケラ"}


def test_write_tags_keeps_symbols():
    # Unlike paths, tags need no ASCII: symbols and Latin letters stay.
    item = {"title": "LOVE☆トロピカ〜ナ", "album": "Ænima", "artist": "A★Teens"}
    written = dict(item)
    tags.write_tags(item, written, enabled=True)
    assert written["title"] == "LOVE☆Toro pika〜Na"
    assert written["album"] == "Ænima" and written["artist"] == "A★Teens"
    assert written["album_original"] is None
    assert written["artist_original"] is None


def test_write_tags_keeps_unknown_kanji():
    # Kanji that UniDic does not know is likely Chinese: kept, rather than
    # read a character at a time ("ZhengTuo").
    item = {"title": "掙脫", "album": "愛のカケラ"}
    written = dict(item)
    tags.write_tags(item, written, enabled=True)
    assert written["title"] == "掙脫" and written["title_original"] is None
    assert written["album"] == "Ai no kakera"


def test_empty_lists():
    assert tags._empty([]) and tags._empty([""]) and tags._empty(None)
    assert not tags._empty(["", "梶浦由記"])


def test_keys_are_media_fields():
    keys = tags.keys()
    assert "title" in keys and "composers" in keys
    assert "work" not in keys  # Not written to files by beets.
    assert all(k in fields.FIELDS for k in keys)
