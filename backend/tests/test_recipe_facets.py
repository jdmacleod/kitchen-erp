"""Filtering the recipes list by tag and by folder, and the values to offer (issue 469)."""

from __future__ import annotations

import httpx
import pytest

from app.services.recipe_facets import count_facets, folders_of, tags_of
from tests.recipes_helpers import TempRepo, recipes_repo  # noqa: F401

# Invented recipes: two folders sharing a prefix, a name with LIKE wildcards, and
# one file whose tags are a string rather than a list.
RECIPES = {
    "baking/moon_loaf.cook": "tags: [vegetarian, bread]",
    "baking/cookies/comet_snaps.cook": "tags: [vegetarian, weeknight]",
    "baking-notes/draft_loaf.cook": "tags: [bread]",
    "mains/star_stew.cook": "tags: [weeknight]",
    "mains/quick_%/dust_bowl.cook": "tags: vegetarian, weeknight",
    "plain_broth.cook": None,
}


@pytest.fixture
async def indexed(admin_client: httpx.AsyncClient, recipes_repo: TempRepo) -> httpx.AsyncClient:  # noqa: F811
    for path, tags in RECIPES.items():
        head = f"---\n{tags}\n---\n" if tags else ""
        recipes_repo.write(path, f"{head}Whisk @egg{{2}}.\n")
    assert (await admin_client.post("/api/v1/recipes/rescan")).status_code == 200
    return admin_client


async def paths(client: httpx.AsyncClient, params: dict) -> list[str]:
    r = await client.get("/api/v1/recipes", params=params)
    assert r.status_code == 200, r.text
    return sorted(i["path"] for i in r.json()["items"])


async def test_a_folder_lists_its_recipes_and_its_sub_folders(indexed: httpx.AsyncClient):
    both = ["baking/cookies/comet_snaps.cook", "baking/moon_loaf.cook"]
    assert await paths(indexed, {"folder": "baking"}) == both  # and not baking-notes/
    assert await paths(indexed, {"folder": "/baking/"}) == both
    assert await paths(indexed, {"folder": "baking/cookies"}) == both[:1]
    assert await paths(indexed, {"folder": "bak"}) == []
    # Typed wildcards match themselves.
    assert await paths(indexed, {"folder": "main_"}) == []
    assert await paths(indexed, {"folder": "mains/quick_%"}) == ["mains/quick_%/dust_bowl.cook"]
    assert len(await paths(indexed, {"folder": "/"})) == len(RECIPES)


async def test_two_tags_list_only_recipes_carrying_both(indexed: httpx.AsyncClient):
    assert await paths(indexed, {"tag": "vegetarian"}) == [
        "baking/cookies/comet_snaps.cook",
        "baking/moon_loaf.cook",
    ]
    assert await paths(indexed, {"tag": ["vegetarian", "weeknight"]}) == [
        "baking/cookies/comet_snaps.cook"
    ]
    assert await paths(indexed, {"tag": "veg"}) == []  # a whole tag, not part of one
    assert (await indexed.get("/api/v1/recipes", params={"tag": ""})).status_code == 422


async def test_tags_written_as_a_string_filter_as_nothing(indexed: httpx.AsyncClient):
    for tag in ("vegetarian, weeknight", "vegetarian", "weeknight"):
        assert "mains/quick_%/dust_bowl.cook" not in await paths(indexed, {"tag": tag})


async def test_filters_combine(indexed: httpx.AsyncClient):
    assert await paths(indexed, {"tag": "weeknight", "folder": "mains"}) == ["mains/star_stew.cook"]
    assert await paths(indexed, {"tag": "vegetarian", "folder": "baking", "q": "moon"}) == [
        "baking/moon_loaf.cook"
    ]


async def test_facets_are_the_tags_and_folders_in_use(indexed: httpx.AsyncClient):
    r = await indexed.get("/api/v1/recipes/facets")
    assert r.status_code == 200, r.text
    assert r.json() == {
        "tags": [
            {"tag": "bread", "count": 2},
            {"tag": "vegetarian", "count": 2},
            {"tag": "weeknight", "count": 2},
        ],
        "folders": [
            {"path": "baking", "count": 2},
            {"path": "baking-notes", "count": 1},
            {"path": "baking/cookies", "count": 1},
            {"path": "mains", "count": 2},
            {"path": "mains/quick_%", "count": 1},
        ],
    }


async def test_every_value_offered_can_be_asked_for(
    admin_client: httpx.AsyncClient,
    recipes_repo: TempRepo,  # noqa: F811
):
    """Long values, and every tag at once: the page may send whatever it was offered."""
    tags = [f"tag-{i}" for i in range(30)] + ["long-" * 60]
    deep = "/".join(["a-long-folder-name" * 5] * 7)
    path = f"{deep}/moon_loaf.cook"
    recipes_repo.write(path, f"---\ntags: [{', '.join(tags)}]\n---\nWhisk @egg{{2}}.\n")
    assert (await admin_client.post("/api/v1/recipes/rescan")).status_code == 200
    offered = (await admin_client.get("/api/v1/recipes/facets")).json()
    assert len(offered["tags"]) == 31
    everything = {
        "tag": [t["tag"] for t in offered["tags"]],
        "folder": offered["folders"][-1]["path"],
    }
    assert len(everything["folder"]) > 500
    assert await paths(admin_client, everything) == [path]


async def test_facets_of_an_empty_index(admin_client: httpx.AsyncClient):
    r = await admin_client.get("/api/v1/recipes/facets")
    assert r.json() == {"tags": [], "folders": []}


@pytest.mark.parametrize("value", [None, "drinks", "basics, drinks", {"a": "b"}, 3, []])
def test_a_value_that_is_not_a_list_has_no_tags(value: object):
    assert tags_of(value) == []


def test_tags_are_counted_once_a_recipe_and_most_used_first():
    assert tags_of(["quick", "quick", "", ["nested"], "soup"]) == ["quick", "soup"]
    found = count_facets([("a.cook", ["soup", "Quick"]), ("b.cook", ["soup", "soup"])])
    assert [(t.tag, t.count) for t in found.tags] == [("soup", 2), ("Quick", 1)]
    assert found.folders == []


def test_folders_run_from_the_outermost():
    assert folders_of("mains/pasta/baked/shells.cook") == [
        "mains",
        "mains/pasta",
        "mains/pasta/baked",
    ]
    assert folders_of("broth.cook") == []
