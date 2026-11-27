# This is free and unencumbered software released into the public domain.
# See https://unlicense.org/ for details.

import pytest

from beetsplug.romanize import aliases

YAIDA = {
    "name": "矢井田瞳",
    "sort-name": "Yaida, Hitomi",
    "aliases": [
        {"name": "Yaiko", "locale": None, "type": "Search hint"},
        {"name": "Hitomi Yaida", "locale": "en", "primary": True},
        {"name": "Yaida Hitomi", "locale": "ja-Latn"},
    ],
}
KOIKE = {"name": "小池令", "sort-name": "Koike, Ryo", "aliases": []}


@pytest.fixture(autouse=True)
def names(monkeypatch):
    table = {}
    monkeypatch.setattr(aliases, "_names", table)
    monkeypatch.setattr(aliases, "_locales", lambda: ["en"])
    return table


def test_latin_name_prefers_locale():
    assert aliases.latin_name(YAIDA) == "Hitomi Yaida"
    assert aliases.latin_name(YAIDA, ["ja-Latn"]) == "Yaida Hitomi"
    # Without a preferred locale, a -Latn locale beats a search hint.
    assert aliases.latin_name(YAIDA, ["de"]) == "Yaida Hitomi"


def test_latin_name_agrees_with_sort_name():
    # Aliases with no locale, in no useful order.
    artist = {
        "name": "室姫深",
        "sort-name": "Murohime, Shin",
        "aliases": [
            {"name": "Ryo", "locale": None},
            {"name": "Minoru Kojima", "locale": None, "type": "Legal name"},
            {"name": "Shin Murohime", "locale": None},
        ],
    }
    assert aliases.latin_name(artist) == "Shin Murohime"
    # Otherwise, a stage name before a legal name.
    artist["aliases"] = artist["aliases"][:2][::-1]
    assert aliases.latin_name(artist) == "Ryo"
    # An alias in a preferred locale still comes first, even a legal name.
    artist["aliases"].append({"name": "Shin", "locale": "en", "type": "Legal name"})
    assert aliases.latin_name(artist) == "Shin"


def test_latin_name_agreement_ignores_long_vowels():
    artist = {
        "name": "竜崎孝路",
        "sort-name": "Ryuuzaki, Kouji",
        "aliases": [{"name": "RYUUZAKI Kouji"}, {"name": "Koji Ryuzaki"}],
    }
    # Both agree with the sort name; mixed capitals lose.
    assert aliases.latin_name(artist) == "Koji Ryuzaki"


def test_latin_name_falls_back_to_sort_name():
    assert aliases.latin_name(KOIKE) == "Ryo Koike"
    assert aliases.latin_name({"name": "誰か", "sort-name": "誰か"}) is None


def test_record_credit(names):
    credit = [
        {"artist": YAIDA, "name": "矢井田瞳", "joinphrase": " & "},
        {"artist": KOIKE, "name": "小池令"},
    ]
    aliases.record(credit, "矢井田瞳 & 小池令", "矢井田 & 小池令")
    assert names["矢井田瞳"] == "Hitomi Yaida"
    assert names["小池令"] == "Ryo Koike"
    assert names["矢井田瞳 & 小池令"] == "Hitomi Yaida & Ryo Koike"
    # An edited credit gets the individual names substituted where possible.
    assert names["矢井田 & 小池令"] == "矢井田 & Ryo Koike"


def test_record_lone_artist_under_another_name(names):
    artist = dict(YAIDA, aliases=YAIDA["aliases"] + [{"name": "やいこ"}])
    aliases.record([{"artist": artist, "name": "矢井田瞳"}], "やいこ", "ヤイコ")
    assert names["やいこ"] == "Hitomi Yaida"  # a known alias of the artist
    assert names["ヤイコ"] is None  # not a known name; nothing to substitute


def test_record_unknown(names):
    aliases.record([{"artist": {"name": "誰か", "sort-name": "誰か"}}], "誰か")
    assert names["誰か"] is None
    assert aliases.known("誰か")
    assert aliases.lookup("誰か") is None


def test_record_keeps_known_names(names):
    # The table is a lockfile: a new credit must not change known names.
    names["矢井田瞳"] = "Yaiko"
    names["小池令"] = None
    credit = [
        {"artist": YAIDA, "name": "矢井田瞳", "joinphrase": " & "},
        {"artist": KOIKE, "name": "小池令"},
    ]
    assert aliases.record(credit, "矢井田瞳 & 小池令") == 0
    assert names["矢井田瞳"] == "Yaiko"
    assert names["小池令"] is None
    # The new credit gets the known names.
    assert names["矢井田瞳 & 小池令"] == "Yaiko & 小池令"

    # Unless forced.
    assert aliases.record(credit, "矢井田瞳 & 小池令", force=True) == 2
    assert names["矢井田瞳"] == "Hitomi Yaida"
    assert names["小池令"] == "Ryo Koike"
    assert names["矢井田瞳 & 小池令"] == "Hitomi Yaida & Ryo Koike"
