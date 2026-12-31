import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import type { PostedPriceUse } from "../api/recipePostedPrices";
import type { RecipeListItem } from "../api/recipes";
import { hits, units } from "./catalog-fixtures";
import { chainLocation, chainLocationId } from "./geo-fixtures";
import { adminUser, jsonResponse, mockApi, renderApp, type RouteHandler } from "./helpers";
import { observationOk } from "./purchase-fixtures";
import { barleyStew, cometCrumble, cookHealth, mountedStatus, quietInbox } from "./recipe-fixtures";

// Prices worth recording (issue 612): the posted prices recipes rest on.

const barley: PostedPriceUse = {
  product: {
    id: "p-barley",
    name: "Barley bag",
    brand: null,
    pack_qty: "1",
    pack_unit: "kg",
    pack_count: null,
    piece_name: null,
  },
  ingredient_name: "Barley",
  price: "4.0000",
  qty: "1",
  unit: "each",
  store_name: "Harbor Market",
  observed_at: "2026-12-03T12:00:00Z",
  stale: true,
  lines: 6,
  recipes: ["Anchor soup", "Barley moon stew", "Cove loaf", "Dune pie", "Harbor bowl"].map(
    (title, i) => ({ id: `r-${i}`, title }),
  ),
};
const leek: PostedPriceUse = {
  ...barley,
  product: { ...barley.product, id: "p-leek", name: "Loose leeks" },
  ingredient_name: "Leek",
  qty: "2",
  unit: "lb",
  stale: false,
  lines: 1,
  recipes: [{ id: "r-0", title: "Anchor soup" }],
};

function mount(path: string, routes: Record<string, RouteHandler>) {
  const calls = mockApi({
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, cookHealth),
    "GET /inbox": () => jsonResponse(200, quietInbox),
    "GET /recipes/status": () => jsonResponse(200, mountedStatus),
    ...routes,
  });
  renderApp(path);
  return calls;
}

const withPosted = (r: RecipeListItem, lines_posted: number): RecipeListItem => ({
  ...r,
  cost: r.cost && { ...r.cost, lines_posted },
});

afterEach(() => localStorage.clear());

describe("the line on the recipes list", () => {
  it("counts the recipes shown that use a posted price and links to them", async () => {
    mount("/cook/recipes", {
      "GET /recipes": () =>
        jsonResponse(200, { items: [withPosted(barleyStew, 2), withPosted(cometCrumble, 0)] }),
    });
    const line = await screen.findByTestId("posted-prices-line");
    expect(line).toHaveTextContent("1 recipe here uses a posted price · Prices worth recording");
    expect(within(line).getByRole("link")).toHaveAttribute("href", "/cook/recipes/posted-prices");
  });

  it("is absent when none does", async () => {
    mount("/cook/recipes", { "GET /recipes": () => jsonResponse(200, { items: [barleyStew] }) });
    await screen.findByText("Barley moon stew");
    expect(screen.queryByTestId("posted-prices-line")).toBeNull();
  });
});

describe("prices worth recording", () => {
  it("lists each product with its posted price and the recipes that use it", async () => {
    mount("/cook/recipes/posted-prices", {
      "GET /recipes/posted-prices": () => jsonResponse(200, { items: [barley, leek] }),
    });
    const list = await screen.findByRole("list", { name: "Prices worth recording" });
    const [first, second] = within(list).getAllByRole("listitem");
    expect(first).toHaveTextContent(/Posted \$4\.00 at Harbor Market, .*2026\s*stale/);
    expect(first).toHaveTextContent(
      "6 lines in 5 recipes: Anchor soup, Barley moon stew, Cove loaf and 2 more",
    );
    expect(second).toHaveTextContent("Posted $4.00 for 2 lb at Harbor Market");
    expect(second).toHaveTextContent("1 line in 1 recipe: Anchor soup");
    expect(second).not.toHaveTextContent("stale");
  });

  it("opens the shelf price with the product chosen, and comes back once it is saved", async () => {
    localStorage.setItem("kerp.lastVendorLocationId", chainLocationId);
    let recorded = false;
    const calls = mount("/cook/recipes/posted-prices", {
      "GET /recipes/posted-prices": () => jsonResponse(200, { items: recorded ? [] : [barley] }),
      "GET /units": () => jsonResponse(200, { items: units }),
      "GET /vendor-locations": () => jsonResponse(200, { items: [chainLocation] }),
      "GET /price-observations": () => jsonResponse(200, { items: [], next_cursor: null }),
      "GET /products/p-barley/prices": () => jsonResponse(200, { points: [], latest: [] }),
      "POST /price-observations": () => {
        recorded = true;
        return jsonResponse(201, observationOk);
      },
    });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("link", { name: "Log shelf price for Barley bag" }));
    expect(await screen.findByText("Barley bag")).toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: "Barcode or product name" })).toBeNull();
    const price = screen.getByLabelText(/^Price/);
    expect(price).toHaveFocus();
    await user.type(price, "4.50");
    await user.click(screen.getByRole("button", { name: "Save price" }));

    expect(await screen.findByText("No recipe rests on a posted price")).toBeInTheDocument();
    await waitFor(() =>
      expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({
        product_id: "p-barley",
        price: "4.50",
      }),
    );
  });

  it("drops a price saved in Capture's drawer, which opens over the list", async () => {
    localStorage.setItem("kerp.lastVendorLocationId", chainLocationId);
    let recorded = false;
    const hit = { ...hits[0], match: "barcode", score: "1" };
    mount("/cook/recipes/posted-prices", {
      "GET /recipes/posted-prices": () => jsonResponse(200, { items: recorded ? [] : [barley] }),
      "GET /units": () => jsonResponse(200, { items: units }),
      "GET /vendor-locations": () => jsonResponse(200, { items: [chainLocation] }),
      "GET /price-observations": () => jsonResponse(200, { items: [], next_cursor: null }),
      "GET /products/search": () => jsonResponse(200, { items: [hit] }),
      [`GET /products/${hits[0].id}/prices`]: () => jsonResponse(200, { points: [], latest: [] }),
      "POST /price-observations": () => {
        recorded = true;
        return jsonResponse(201, observationOk);
      },
    });
    const user = userEvent.setup();
    await screen.findByRole("link", { name: "Log shelf price for Barley bag" });
    await user.click(screen.getAllByRole("button", { name: /Capture/ })[0]);
    await user.click(await screen.findByRole("link", { name: /Log a shelf price/ }));
    const drawer = await screen.findByRole("dialog", { name: "Log a shelf price" });
    await user.type(
      await within(drawer).findByRole("combobox", { name: "Barcode or product name" }),
      hits[0].barcode ?? "",
    );
    await user.type(await within(drawer).findByLabelText(/^Price/), "4.50");
    await user.click(within(drawer).getByRole("button", { name: "Save price" }));

    expect(await screen.findByText("No recipe rests on a posted price")).toBeInTheDocument();
  });

  it("says the list couldn't load, never that it is empty", async () => {
    mount("/cook/recipes/posted-prices", {
      "GET /recipes/posted-prices": () =>
        jsonResponse(500, { error: { code: "internal", message: "It broke." } }),
    });
    expect(await screen.findByText(/Couldn't load the prices/)).toBeInTheDocument();
    expect(screen.queryByText("No recipe rests on a posted price")).toBeNull();
  });
});
