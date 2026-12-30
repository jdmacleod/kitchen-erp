import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { IngredientMatch } from "../api/catalog";
import type { CleanupSuggestion } from "../api/catalogCleanup";
import type { IngredientWithKinds, RelatedIngredient } from "../api/ingredientParent";
import { flour, flourId, flourProduct, units } from "./catalog-fixtures";
import { adminUser, jsonResponse, mockApi, renderApp } from "./helpers";
import {
  cookHealth,
  emptyHistory,
  mountedStatus,
  quietInbox,
  stewCost,
  stewRecipe,
} from "./recipe-fixtures";

// What an ingredient is a kind of, as bourbon is of whiskey (issue 525).

const meal: IngredientMatch = {
  kind: "ingredient",
  id: "i-moonmeal",
  key: null,
  name: "moonmeal",
  canonical_unit: "g",
  active: true,
  category: "pantry",
  category_key: "pantry",
  matched_spelling: null,
  exact: false,
};
const parent: RelatedIngredient = { id: "i-moonmeal", name: "moonmeal" };

function mountIngredient(start: Partial<IngredientWithKinds>, refuse = false) {
  let current: IngredientWithKinds = { ...flour, ...start };
  const path = `/ingredients/${flourId}`;
  const calls = mockApi({
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, cookHealth),
    "GET /inbox": () => jsonResponse(200, quietInbox),
    "GET /units": () => jsonResponse(200, { items: units }),
    [`GET ${path}`]: () => jsonResponse(200, current),
    [`GET ${path}/offers`]: () => jsonResponse(200, { items: [], stale_after_days: 90 }),
    [`GET ${path}/recipes`]: () => jsonResponse(200, { items: [], total: 0 }),
    "GET /products": () => jsonResponse(200, { items: [flourProduct], next_cursor: null }),
    "GET /recipes": () => jsonResponse(200, { items: [] }),
    "GET /ingredients/search": () => jsonResponse(200, { items: [meal] }),
    [`PUT ${path}/parent`]: () => {
      if (refuse)
        return jsonResponse(409, {
          error: { code: "parent_is_kind", message: "moonmeal is itself a kind of grain." },
        });
      current = { ...current, parent, recomputed: 2 };
      return jsonResponse(200, current);
    },
    [`DELETE ${path}/parent`]: () => {
      current = { ...current, parent: null, recomputed: 1 };
      return jsonResponse(200, current);
    },
  });
  renderApp(`/catalog/ingredients/${flourId}`);
  return calls;
}

async function choose(section: HTMLElement) {
  const user = userEvent.setup();
  await user.click(within(section).getByRole("button", { name: "Say what it's a kind of" }));
  expect(within(section).getByRole("button", { name: "Save" })).toBeDisabled();
  await user.type(within(section).getByRole("combobox", { name: "Broader ingredient" }), "moon");
  await user.click(await within(section).findByRole("option", { name: /moonmeal/ }));
  await user.click(within(section).getByRole("button", { name: "Save" }));
  return user;
}

describe("A kind of, on the ingredient page", () => {
  it("saves the parent, then removes it", async () => {
    const calls = mountIngredient({});
    const section = await screen.findByTestId("kind-of");
    const user = await choose(section);
    expect(await screen.findByTestId("notice")).toHaveTextContent("Saved. 2 recipes recomputed.");
    expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ parent_id: "i-moonmeal" });
    expect(within(section).getByRole("link", { name: "moonmeal" })).toHaveAttribute(
      "href",
      "/catalog/ingredients/i-moonmeal",
    );
    await user.click(within(section).getByRole("button", { name: "Remove" }));
    expect(
      await within(section).findByRole("button", { name: "Say what it's a kind of" }),
    ).toBeInTheDocument();
  });

  it("says why a parent was refused, and keeps the form", async () => {
    mountIngredient({}, true);
    const section = await screen.findByTestId("kind-of");
    await choose(section);
    expect(await within(section).findByRole("alert")).toHaveTextContent(
      "moonmeal is itself a kind of grain.",
    );
    expect(within(section).getByRole("button", { name: "Save" })).toBeEnabled();
  });

  it("lists the kinds of an ingredient that has them, and offers no parent", async () => {
    mountIngredient({ kinds: [{ id: "i-rye", name: "moonrye" }] });
    const section = await screen.findByTestId("kind-of");
    expect(within(section).getByRole("heading")).toHaveTextContent(`Kinds of ${flour.name}`);
    expect(within(section).getByRole("link", { name: "moonrye" })).toBeInTheDocument();
    expect(within(section).queryByRole("button")).not.toBeInTheDocument();
  });
});

describe("a cost line priced by a kind", () => {
  async function words(pinned: boolean) {
    const cost = stewCost();
    const [first, ...rest] = cost.lines;
    mockApi({
      "GET /auth/me": () => jsonResponse(200, adminUser),
      "GET /health": () => jsonResponse(200, cookHealth),
      "GET /inbox": () => jsonResponse(200, quietInbox),
      "GET /recipes/status": () => jsonResponse(200, mountedStatus),
      "GET /recipes/r-barley": () => jsonResponse(200, stewRecipe),
      "GET /recipes/r-barley/cost": () =>
        jsonResponse(200, {
          ...cost,
          lines: [{ ...first, pinned, kind_used: "moon barley" }, ...rest],
        }),
      "GET /recipes/r-barley/cost/history": () => jsonResponse(200, emptyHistory),
    });
    renderApp("/cook/recipes/r-barley");
    return screen.findByTestId("priced-as-kind");
  }

  it("names the kind and says why", async () => {
    expect(await words(false)).toHaveTextContent(
      "Priced as moon barley, a kind of pearl barley: no pearl barley product has a price yet.",
    );
  });

  it("claims nothing about other prices when the product is pinned", async () => {
    expect(await words(true)).toHaveTextContent("Priced as moon barley, a kind of pearl barley.");
  });
});

describe("Tidy the catalog", () => {
  it("offers the link by itself, never with the others", async () => {
    const suggestion: CleanupSuggestion = {
      key: "ingredient_parent:i-rye:abc",
      kind: "ingredient_parent",
      subject_id: "i-rye",
      subject: "moonrye",
      before: "not linked",
      after: "a kind of moonmeal",
      reason: "recipes that say moonmeal can then use a moonrye price when moonmeal has none",
      ready: true,
      value: "i-moonmeal",
      choosable: false,
      confidence: "guess",
      consequences: [],
      fingerprint: "",
    };
    const calls = mockApi({
      "GET /auth/me": () => jsonResponse(200, adminUser),
      "GET /health": () => jsonResponse(200, cookHealth),
      "GET /inbox": () => jsonResponse(200, quietInbox),
      "GET /catalog/cleanup": () => jsonResponse(200, { items: [suggestion] }),
      "POST /catalog/cleanup/apply": () =>
        jsonResponse(200, {
          applied: 1,
          gone: [],
          held: [],
          results: [
            {
              key: suggestion.key,
              prices_renormalized: 0,
              recipes_recomputed: 2,
              recipes_failed: 1,
              measures_dropped: 0,
              measures_rewritten: 0,
            },
          ],
        }),
    });
    renderApp("/catalog/cleanup");
    expect(
      await screen.findByRole("heading", { name: /Kinds of a broader ingredient/ }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Accept these/ })).not.toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: /^Link/ }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({
        keys: ["ingredient_parent:i-rye:abc"],
      }),
    );
    expect(await screen.findByTestId("notice")).toHaveTextContent(
      "Linked as a kind of moonmeal: 2 recipes recomputed, 1 couldn't be; run kerp recompute-costs.",
    );
  });
});
