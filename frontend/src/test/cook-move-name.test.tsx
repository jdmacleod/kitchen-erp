import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { IngredientMatch, IngredientSummary } from "../api/catalog";
import type { NameUse } from "../api/recipeNames";
import {
  adminUser,
  errorResponse,
  jsonResponse,
  mockApi,
  renderApp,
  type RouteHandler,
} from "./helpers";
import {
  cookHealth,
  emptyHistory,
  mountedStatus,
  quietInbox,
  stewCost,
  stewRecipe,
} from "./recipe-fixtures";

// Moving a recipe name to another ingredient from the cost table (issue 524).

const pearl: IngredientSummary = {
  id: "i-pearl-barley",
  name: "pearl barley",
  canonical_unit: "g",
  active: true,
  category: "pantry",
  category_key: "pantry",
};
const flakes: IngredientSummary = { ...pearl, id: "i-flakes", name: "barley flakes" };
const match: IngredientMatch = {
  ...flakes,
  kind: "ingredient",
  key: null,
  matched_spelling: null,
  exact: false,
};
const recipe = (n: number) => ({ id: `r${n}`, title: `Stew ${n}`, path: `stew-${n}.cook` });
const use: NameUse = {
  name_norm: "pearl barley",
  ingredient: pearl,
  other_names: ["pearl barleys"],
  lines: 9,
  recipes: [1, 2, 3, 4, 5, 6, 7].map(recipe),
  pins: 1,
  own_name: false,
};

function mount(routes: Record<string, RouteHandler> = {}) {
  const calls = mockApi({
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, cookHealth),
    "GET /inbox": () => jsonResponse(200, quietInbox),
    "GET /recipes/status": () => jsonResponse(200, mountedStatus),
    "GET /recipes/r-barley": () => jsonResponse(200, stewRecipe),
    "GET /recipes/r-barley/cost": () => jsonResponse(200, stewCost()),
    "GET /recipes/r-barley/cost/history": () => jsonResponse(200, emptyHistory),
    "GET /ingredients/search": () => jsonResponse(200, { items: [match] }),
    "GET /recipes/resolve/move": () => jsonResponse(200, use),
    ...routes,
  });
  renderApp("/cook/recipes/r-barley");
  return calls;
}

async function openPanel() {
  const user = userEvent.setup();
  const [barley] = await screen.findAllByTestId("cost-row");
  const button = within(barley).getByRole("button", { name: "Resolve to another ingredient…" });
  await user.click(button);
  return { user, button, panel: await within(barley).findByTestId("move-name") };
}

async function choose(user: ReturnType<typeof userEvent.setup>, panel: HTMLElement) {
  await user.type(await within(panel).findByRole("combobox", { name: "Move it to" }), "flakes");
  await waitFor(() => expect(within(panel).getAllByRole("option").length).toBeGreaterThan(0));
  await user.keyboard("{ArrowDown}{Enter}");
}

describe("moving a name to another ingredient", () => {
  it("says what will move, and moves it only on the button that names the ingredient", async () => {
    const calls = mount({
      "POST /recipes/resolve/move": () =>
        jsonResponse(200, {
          name_norm: "pearl barley",
          ingredient: flakes,
          lines: 9,
          recipes: 7,
          unpinned: 1,
        }),
    });
    const { user, button, panel } = await openPanel();
    await waitFor(() => expect(panel).toHaveTextContent("9 lines in 7 recipes"));
    expect(panel).toHaveTextContent("Stew 1, Stew 2, Stew 3, Stew 4, Stew 5 and 2 more.");
    expect(panel).toHaveTextContent("This includes ‘pearl barleys’.");
    expect(panel).toHaveTextContent("1 pinned product will be unpinned");
    expect(within(panel).getByRole("button", { name: "Move" })).toBeDisabled();

    await choose(user, panel);
    const go = await within(panel).findByRole("button", { name: "Move to barley flakes" });
    const posts = () => calls.filter((c) => c.method === "POST");
    expect(posts()).toHaveLength(0);
    await user.click(go);
    expect(await screen.findByTestId("notice")).toHaveTextContent(
      "barley flakes: 9 lines in 7 recipes.",
    );
    expect(posts()[0]).toMatchObject({
      path: "/recipes/resolve/move",
      body: {
        name_norm: "pearl barley",
        from_ingredient_id: "i-pearl-barley",
        ingredient_id: "i-flakes",
      },
    });
    expect(screen.queryByTestId("move-name")).not.toBeInTheDocument();
    expect(button).toHaveFocus();
  });

  it("offers to create the moved name, though it still names the old ingredient", async () => {
    const source: IngredientMatch = {
      ...match,
      id: pearl.id,
      name: "barley",
      matched_spelling: "pearl barley",
      exact: true,
    };
    mount({ "GET /ingredients/search": () => jsonResponse(200, { items: [source] }) });
    const { user, panel } = await openPanel();
    const box = await within(panel).findByRole("combobox", { name: "Move it to" });
    await user.type(box, "Pearl barley");
    expect(
      await within(panel).findByRole("option", { name: /Create new ingredient “Pearl barley”/ }),
    ).toBeInTheDocument();
    // Its own name still can't be created again.
    await user.clear(box);
    await user.type(box, "barley");
    await waitFor(() => expect(within(panel).getAllByRole("option")).toHaveLength(1));
  });

  it("keeps the panel and says why when the server refuses", async () => {
    mount({
      "POST /recipes/resolve/move": () =>
        errorResponse(409, "alias_taken", "“pearl barley” is the name of Moon barley."),
    });
    const { user, panel } = await openPanel();
    await choose(user, panel);
    await user.click(await within(panel).findByRole("button", { name: "Move to barley flakes" }));
    expect(await within(panel).findByRole("alert")).toHaveTextContent("the name of Moon barley");
  });

  it("says an ingredient's own name can't move, and offers nothing to choose", async () => {
    mount({
      "GET /recipes/resolve/move": () => jsonResponse(200, { ...use, own_name: true }),
    });
    const { user, button, panel } = await openPanel();
    await waitFor(() => expect(panel).toHaveTextContent("own name, so it can't move"));
    expect(within(panel).queryByRole("combobox")).not.toBeInTheDocument();
    await user.click(within(panel).getByRole("button", { name: "Close" }));
    expect(button).toHaveFocus();
  });
});
