import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { IngredientMatch } from "../api/catalog";
import type { IngredientMadeFrom, MadeFrom } from "../api/madeFrom";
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

// What an ingredient is made from: one of a fruit gives so much juice (issue 524).

const lime: IngredientMatch = {
  kind: "ingredient",
  id: "i-moonlime",
  key: null,
  name: "moonlime",
  canonical_unit: "each",
  active: true,
  category: "produce",
  category_key: "produce",
  matched_spelling: null,
  exact: false,
};
const source: MadeFrom = {
  ingredient_id: "i-moonlime",
  ingredient_name: "moonlime",
  qty: "30.0000",
  unit: "ml",
  confirmed: false,
};

function mountIngredient(start: MadeFrom | null, hash = "") {
  let current: IngredientMadeFrom = { ...flour, made_from: start };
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
    "GET /ingredients/search": () => jsonResponse(200, { items: [lime] }),
    [`PUT ${path}/made-from`]: (call) => {
      const body = call.body as { qty: string; unit: string; confirmed: boolean };
      current = { ...current, made_from: { ...source, ...body }, recomputed: 9 };
      return jsonResponse(200, current);
    },
    [`DELETE ${path}/made-from`]: () => {
      current = { ...current, made_from: null, recomputed: 1 };
      return jsonResponse(200, current);
    },
  });
  renderApp(`/catalog/ingredients/${flourId}${hash}`);
  return calls;
}

describe("Made from, on the ingredient page", () => {
  it("saves what one of the fruit gives, as an estimate", async () => {
    const calls = mountIngredient(null);
    const user = userEvent.setup();
    const section = await screen.findByTestId("made-from");
    await user.click(within(section).getByRole("button", { name: "Say what it's made from" }));
    const save = within(section).getByRole("button", { name: "Save" });
    expect(save).toBeDisabled();
    await user.type(within(section).getByRole("combobox", { name: "Made from" }), "moon");
    await user.click(await within(section).findByRole("option", { name: /moonlime/ }));
    await user.type(within(section).getByRole("textbox", { name: "1 moonlime gives" }), "30");
    await user.selectOptions(within(section).getByRole("combobox", { name: "Unit" }), "ml");
    await user.click(save);
    expect(await screen.findByTestId("notice")).toHaveTextContent("Saved. 9 recipes recomputed.");
    expect(calls.find((c) => c.method === "PUT")?.body).toEqual({
      ingredient_id: "i-moonlime",
      qty: "30",
      unit: "ml",
      confirmed: false,
    });
    expect(section).toHaveTextContent("1 moonlime gives 30 ml");
    expect(within(section).getByText("estimate")).toBeInTheDocument();
  });

  it("confirms an estimate as it stands, and removes it", async () => {
    const calls = mountIngredient(source);
    const user = userEvent.setup();
    const section = await screen.findByTestId("made-from");
    await user.click(within(section).getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(within(section).queryByText("estimate")).not.toBeInTheDocument());
    expect(calls.find((c) => c.method === "PUT")?.body).toMatchObject({
      qty: "30.0000",
      confirmed: true,
    });
    await user.click(within(section).getByRole("button", { name: "Remove" }));
    expect(
      await within(section).findByRole("button", { name: "Say what it's made from" }),
    ).toBeInTheDocument();
  });
});

describe("the link to confirm an estimate", () => {
  it("scrolls to the section once the page has loaded", async () => {
    // jsdom has no scrollIntoView.
    const scrolled = vi.fn();
    Element.prototype.scrollIntoView = scrolled;
    mountIngredient(source, "#made-from-heading");
    const section = await screen.findByTestId("made-from");
    await waitFor(() => expect(scrolled.mock.contexts).toContain(section));
  });
});

describe("a cost line costed from the fruit", () => {
  function mountRecipe(made: MadeFrom) {
    const cost = stewCost();
    const [first, ...rest] = cost.lines;
    mockApi({
      "GET /auth/me": () => jsonResponse(200, adminUser),
      "GET /health": () => jsonResponse(200, cookHealth),
      "GET /inbox": () => jsonResponse(200, quietInbox),
      "GET /recipes/status": () => jsonResponse(200, mountedStatus),
      "GET /recipes/r-barley": () => jsonResponse(200, stewRecipe),
      "GET /recipes/r-barley/cost": () =>
        jsonResponse(200, { ...cost, lines: [{ ...first, made_from: made }, ...rest] }),
      "GET /recipes/r-barley/cost/history": () => jsonResponse(200, emptyHistory),
    });
    renderApp("/cook/recipes/r-barley");
  }

  it("says what it was costed from, and links an estimate to where it is confirmed", async () => {
    mountRecipe(source);
    const words = await screen.findByTestId("made-from");
    expect(words).toHaveTextContent(
      "Costed from moonlime: 1 moonlime gives 30 ml, an estimate to confirm.",
    );
    expect(within(words).getByRole("link")).toHaveAttribute(
      "href",
      "/catalog/ingredients/i-pearl-barley#made-from-heading",
    );
  });

  it("asks for nothing once the yield is confirmed", async () => {
    mountRecipe({ ...source, confirmed: true });
    const words = await screen.findByTestId("made-from");
    expect(words).toHaveTextContent("1 moonlime gives 30 ml.");
    expect(within(words).queryByRole("link")).not.toBeInTheDocument();
  });
});
