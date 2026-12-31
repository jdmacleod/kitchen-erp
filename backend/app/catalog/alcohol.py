"""Which ingredients are alcoholic drinks (20, "Alcohol").

The CPI's "food at home" leaves alcohol out, so the price changes page does too.
Nothing in the catalog marks it: it shares "beverages" with juice and coffee.

An ingredient from the standard list is decided by ``KEYS`` alone, reviewed by hand.
One the household added itself is decided by its name, in whole words, and only when
the drink is what the name *is*: "red wine" and "wine, red" are alcohol; "red wine
vinegar", "beer bread" and "whiskey sour mix" are something else made with it.

Bottles sold as food are food: cooking wines, bitters and extracts.
"""

from __future__ import annotations

import re

from app.catalog.names import normalize_name

KEYS: frozenset[str] = frozenset(
    {
        "absinthe",
        "amaretto",
        "amaro-nonino",
        "aperol",
        "beer",
        "benedictine",
        "bourbon",
        "brandy",
        "cachaca",
        "campari",
        "coffee-liqueur",
        "cognac",
        "creme-de-mure",
        "creme-de-violette",
        "dark-rum",
        "dry-sherry",
        "dry-vermouth",
        "falernum",
        "gin",
        "green-chartreuse",
        "hard-cider",
        "islay-scotch",
        "lillet-blanc",
        "limoncello",
        "maraschino-liqueur",
        "mezcal",
        "orange-curacao",
        "orange-liqueur",
        "overproof-rum",
        "passion-fruit-liqueur",
        "pisco",
        "prosecco",
        "red-wine",
        "rhum-agricole",
        "rum",
        "rye-whiskey",
        "sake",
        "scotch-whisky",
        "sparkling-wine",
        "sweet-vermouth",
        "tequila",
        "vanilla-vodka",
        "vodka",
        "whiskey",
        "white-wine",
        "yellow-chartreuse",
    }
)

# The last word of a name that is a drink. "cider" alone is juice in the US.
_HEADS = frozenset(
    {
        "absinthe",
        "ale",
        "amaretto",
        "amaro",
        "aperol",
        "aquavit",
        "armagnac",
        "beer",
        "bourbon",
        "brandy",
        "burgundy",
        "cabernet",
        "cachaca",
        "calvados",
        "campari",
        "cava",
        "chablis",
        "champagne",
        "chardonnay",
        "chartreuse",
        "chianti",
        "cognac",
        "curacao",
        "gin",
        "grappa",
        "ipa",
        "kirsch",
        "lager",
        "limoncello",
        "liqueur",
        "madeira",
        "malbec",
        "marsala",
        "mead",
        "merlot",
        "mezcal",
        "moscato",
        "pilsner",
        "pisco",
        "port",
        "porter",
        "prosecco",
        "riesling",
        "rioja",
        "rose",
        "rum",
        "sake",
        "sangria",
        "schnapps",
        "scotch",
        "sherry",
        "shochu",
        "soju",
        "spirit",
        "stout",
        "syrah",
        "tequila",
        "vermouth",
        "vodka",
        "whiskey",
        "whisky",
        "wine",
        "zinfandel",
    }
)
_ENDINGS = (
    "hard cider",
    "hard seltzer",
    "pinot grigio",
    "pinot noir",
    "sauvignon blanc",
    "cabernet sauvignon",
    "triple sec",
)
# Names that end in one of those words and are not alcohol, or are sold as food.
_NOT = (
    "birch beer",
    "butter beer",
    "cooking sherry",
    "cooking wine",
    "ginger ale",
    "ginger beer",
    "rice wine",
    "root beer",
    "shaoxing wine",
)
_WITHOUT = re.compile(
    r"\b(non[ -]?alcoholic|alcohol[ -]?free|de-?alcoholi[sz]ed|zero[ -]proof|0[.]0)\b"
)


def is_alcohol(slug: str, name: str) -> bool:
    """Whether an ingredient is an alcoholic drink, from its standard key or its name."""
    if not slug.startswith("local."):
        return slug in KEYS
    if _WITHOUT.search(name.lower()):
        return False
    # "wine, red" and "rum (white)" name the thing first and describe it after.
    text = normalize_name(re.split(r"[,(]", name)[0])
    # As written, and with a plural's "s" taken off: "ginger beers" is ginger beer.
    readings = (text, text.removesuffix("s"))
    if any(r.endswith(_NOT) for r in readings):
        return False
    return any(r.endswith(_ENDINGS) or r.rsplit(" ", 1)[-1] in _HEADS for r in readings)
