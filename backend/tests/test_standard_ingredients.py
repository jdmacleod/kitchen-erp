"""The standard list's structure (03, 1G, criterion 79). References are checked by
`kerp ingredients check`, not here: CI has no USDA release."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.catalog import categories
from app.catalog.names import normalize_name
from app.catalog.standard import StandardListError, by_key, parse, standard_list

HEADER = "format: kitchen-erp-standard-ingredients/1\ningredients:\n"


def test_the_tracked_list_validates():
    entries = standard_list().ingredients
    assert len(entries) > 100
    assert all(categories.key(e.category) == e.category for e in entries)


def test_the_review_decisions_are_in_the_list():
    keys = set(by_key())
    # Flat: the abstract parents are gone (VC6).
    assert not {"butter", "milk", "cheese", "chicken", "vinegar", "cooking-oil"} & keys
    # VI1 beans split; VI2 lemon parts (juice an entry since Tier F, as lime's is);
    # VI3 drinks; VI4 toasted sesame oil.
    assert {
        "dried-black-beans",
        "canned-black-beans",
        "dried-kidney-beans",
        "canned-kidney-beans",
    } <= keys
    assert {"lemon", "lemon-juice", "bottled-lemon-juice"} <= keys and "lemon-zest" not in keys
    assert {"coffee", "red-wine", "white-wine", "beer", "vodka", "rum", "whiskey"} <= keys
    assert {"sesame-oil", "toasted-sesame-oil"} <= keys


def test_the_seasonal_produce_decisions_are_in_the_list():
    # #111: a bare word that could mean several entries maps to none of them (L1-L3),
    # so typing it lists them all rather than picking one.
    entries = standard_list().ingredients
    named = {normalize_name(t): e.key for e in entries for t in (e.name, *e.spellings)}
    for word in ("bell pepper", "winter squash", "lettuce"):
        assert normalize_name(word) not in named, word
    keys = set(by_key())
    assert {
        "green-bell-pepper",
        "red-bell-pepper",
        "yellow-bell-pepper",
        "orange-bell-pepper",
    } <= keys
    assert {"butternut-squash", "acorn-squash", "spaghetti-squash"} <= keys
    # L4: "yam" stays on sweet potato, as US stores label it.
    assert named[normalize_name("yam")] == "sweet-potato"
    # L5: lima beans are the fresh entry; no dried one yet.
    assert "lima-beans" in keys and "dried-lima-beans" not in keys
    # L6 and L7: pomegranate and corn on the cob are counted; arils are a note.
    entry = by_key()
    assert (entry["pomegranate"].unit, entry["pomegranate"].measures) == ("each", ())
    assert entry["corn-on-the-cob"].unit == "each"
    # Corn: the raw record is by the ear, so it is corn on the cob's, and so is
    # "sweet corn"; loose kernels reference the frozen record.
    assert (entry["corn-on-the-cob"].fdc, entry["corn-kernels"].fdc) == (169998, 168398)
    assert named[normalize_name("sweet corn")] == "corn-on-the-cob"


def test_the_bar_decisions_are_in_the_list():
    # Tier F: a bare word that names several bottles is no entry's spelling, so typing
    # it lists them all; a style is its own entry; a maker's bottle keeps its name.
    entries = standard_list().ingredients
    named = {normalize_name(t): e.key for e in entries for t in (e.name, *e.spellings)}
    for word in ("vermouth", "maraschino", "chartreuse", "coconut cream", "rye", "bitters"):
        assert normalize_name(word) not in named, word
    assert named[normalize_name("white rum")] == "rum"
    assert named[normalize_name("triple sec")] == "orange-liqueur"
    assert named[normalize_name("champagne")] == "sparkling-wine"
    assert named[normalize_name("maraschino cherry")] == "cocktail-cherry"
    assert named[normalize_name("aromatic bitters")] == "angostura-bitters"
    entry = by_key()
    assert {"bourbon", "rye-whiskey", "scotch-whisky", "dark-rum", "prosecco"} <= set(entry)
    assert entry["campari"].proper_noun and entry["campari"].name == "Campari"
    assert all(entry[k].unit == "ml" for k in ("lemon-juice", "simple-syrup", "orange-juice"))


def test_the_baking_decisions_are_in_the_list():
    # Tier G: a whole spice is its own entry and a bare spice word means the ground one;
    # the four bare staples name what a baking recipe means by them.
    named = {
        normalize_name(t): e.key
        for e in standard_list().ingredients
        for t in (e.name, *e.spellings)
    }
    for word, key in [
        ("cinnamon", "ground-cinnamon"),
        ("nutmeg", "ground-nutmeg"),
        ("cloves", "ground-cloves"),
        ("allspice", "ground-allspice"),
        ("sugar", "granulated-sugar"),
        ("flour", "all-purpose-flour"),
        ("butter", "unsalted-butter"),
        ("yeast", "active-dry-yeast"),
        ("whole allspice", "allspice-berries"),
        ("star anise pods", "star-anise"),
        ("bittersweet chocolate", "dark-chocolate"),
    ]:
        assert named[normalize_name(word)] == key, word
    assert normalize_name("pie crust") not in named  # frozen or refrigerated
    assert named[normalize_name("coriander seed")] == "coriander-seed"  # no longer ground's
    entry = by_key()
    whole = (
        "whole-cloves",
        "whole-nutmeg",
        "cinnamon-sticks",
        "green-cardamom-pods",
        "black-peppercorns",
    )
    assert all(entry[k].category == "spices" and entry[k].fdc is None for k in whole)
    assert entry["dutch-process-cocoa"].proper_noun


def test_the_recipe_collection_decisions_are_in_the_list():
    # Tier H: what a household's recipes call for that the earlier tiers lacked. A cut
    # is its own entry beside its animal; jarred peppers are named for the jar.
    named = {
        normalize_name(t): e.key
        for e in standard_list().ingredients
        for t in (e.name, *e.spellings)
    }
    for word, key in [
        ("cherry peppers", "pickled-cherry-peppers"),
        ("black-eyed peas", "dried-black-eyed-peas"),
        ("sweet rice flour", "glutinous-rice-flour"),
        ("seasoning sauce", "thai-seasoning-sauce"),
        ("curing salt", "pink-curing-salt"),
        ("pa thong ko", "youtiao"),
        ("vegetable base", "stock-concentrate"),
    ]:
        assert named[normalize_name(word)] == key, word
    assert normalize_name("pink salt") not in named  # Himalayan salt, not the cure
    entry = by_key()
    assert entry["duck"].fdc and entry["duck-legs"].fdc is None  # no shared reference
    assert entry["castelvetrano-olives"].proper_noun
    assert entry["thai-seasoning-sauce"].proper_noun


def test_the_recipe_passes_decisions_are_in_the_list():
    # Tier I: what the three recipe-collection passes call for. A near neighbour that
    # does not swap is its own entry, and the note says which one it is not.
    named = {
        normalize_name(t): e.key
        for e in standard_list().ingredients
        for t in (e.name, *e.spellings)
    }
    for word, key in [
        ("sparkling sugar", "sanding-sugar"),
        ("dried fruit", "mixed-dried-fruit"),
        ("crescenza", "stracchino"),
        ("tao jiao", "thai-soybean-paste"),
        ("process cheese", "processed-cheese"),
    ]:
        assert named[normalize_name(word)] == key, word
    entry = by_key()
    # No two entries share a reference.
    assert entry["sesame-seeds"].fdc and entry["black-sesame-seeds"].fdc is None
    assert entry["tahini"].fdc != entry["chinese-sesame-paste"].fdc
    assert entry["american-cheese"].fdc != entry["processed-cheese"].fdc
    assert entry["american-cheese"].proper_noun and entry["italian-seasoning"].proper_noun


def test_the_year_end_recipe_decisions_are_in_the_list():
    # Tier J: what the top recipes of 2024 to 2026 call for. A bare "mustard seed" is the
    # yellow one; a whole spice and its ground form stay apart.
    named = {
        normalize_name(t): e.key
        for e in standard_list().ingredients
        for t in (e.name, *e.spellings)
    }
    for word, key in [
        ("mustard seed", "yellow-mustard-seed"),
        ("black mustard seed", "brown-mustard-seed"),
        ("ground sumac", "sumac"),
        ("grated coconut", "fresh-coconut"),
        ("vegetable stock", "vegetable-broth"),
    ]:
        assert named[normalize_name(word)] == key, word
    entry = by_key()
    assert entry["sumac-berries"].fdc is None
    assert entry["hard-cider"].fdc is None and entry["green-tomato"].fdc != entry["tomato"].fdc
    assert entry["new-potatoes"].parent == "potato"
    assert entry["brazil-nuts"].proper_noun and entry["scotch-bonnet"].proper_noun


def test_proper_nouns_are_the_only_capitals():
    capitalized = {e.key for e in standard_list().ingredients if e.name != e.name.lower()}
    assert capitalized == {e.key for e in standard_list().ingredients if e.proper_noun}


def _one(**fields) -> str:
    body = {
        "key": "leek",
        "name": "leek",
        "category": "produce",
        "perishability": "refrigerated",
        "keep": "{room: null, fridge: 14, freezer: 300}",
        "unit": "g",
        **fields,
    }
    lines = [
        f"  - {k}: {v}" if i == 0 else f"    {k}: {v}" for i, (k, v) in enumerate(body.items())
    ]
    return "\n".join(lines) + "\n"


@pytest.mark.parametrize(
    ("entries", "problem"),
    [
        (_one() + _one(), "appears twice"),
        (_one(name="Leek"), "not lowercase"),
        (_one() + _one(key="leeks", name="leek!"), "is also leek's"),
        (_one(spellings="[leek]"), "its own name"),
        (_one() + _one(key="ramp", name="ramp", spellings="[Leek]"), "is leek's name"),
        (
            _one(spellings="[wild onion]")
            + _one(key="ramp", name="ramp", spellings="[wild onion]"),
            "also leek's",
        ),
        (_one(key="ramp") + _one(key="leek", name="leek2"), "not sorted"),
    ],
)
def test_cross_entry_rules(entries, problem):
    with pytest.raises(StandardListError, match=problem):
        parse(HEADER + entries)


@pytest.mark.parametrize(
    "entry",
    [
        _one(key="Leek"),
        _one(key="local.leek"),
        _one(category="vegetables"),
        _one(unit="lb"),
        _one(colour="green"),
        _one(measures="[{label: stalk, qty: 80}]"),
        _one(keep="{room: null, fridge: -1, freezer: null}"),
        _one(keep="{room: null, fridge: 1.5, freezer: null}"),
        _one(keep="{room: null, fridge: 7}"),
        _one(keep='{room: null, fridge: "7", freezer: null}'),
    ],
)
def test_entry_shape(entry):
    with pytest.raises(ValidationError):
        parse(HEADER + entry)


def test_measure_quantities_are_decimal_text():
    parsed = parse(HEADER + _one(measures='[{label: stalk, qty: "80.5"}]'))
    assert str(parsed.ingredients[0].measures[0].qty) == "80.5"


def test_no_spelling_normalizes_to_nothing():
    for e in standard_list().ingredients:
        assert all(normalize_name(s) for s in e.spellings)
