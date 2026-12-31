import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { NeedsBridgeItem } from "../api/pricebook";
import type { PurchaseLine, PurchaseLineProduct } from "../api/purchases";
import { flourProduct, units } from "./catalog-fixtures";
import { chainLocation, marketLocation } from "./geo-fixtures";
import { adminUser, jsonResponse, mockApi, renderApp } from "./helpers";
import { aliasLine, receiptPurchase, receiptPurchaseId } from "./purchase-fixtures";

// Issue 592: the bridges page puts what a recipe uses or the household buys often
// first, and a receipt's review offers a missing pack without asking for it.

const flour = { ...aliasLine.product, id: "prod-flour" } as PurchaseLineProduct;
const base = `/purchases/${receiptPurchaseId}`;

function routes() {
  return {
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok" }),
    "GET /units": () => jsonResponse(200, { items: units }),
    "GET /vendor-locations": () => jsonResponse(200, { items: [chainLocation, marketLocation] }),
    "GET /ingest-jobs": () => jsonResponse(200, { items: [] }),
    "GET /ingredients": () => jsonResponse(200, { items: [], next_cursor: null }),
  };
}

function bridge(n: number, name: string, use: Partial<NeedsBridgeItem>): NeedsBridgeItem {
  return {
    ingredient: { id: `ing-${n}`, name: name.toLowerCase(), canonical_unit: "g" },
    product: { id: `prod-${n}`, name, brand: null, pack_qty: null, pack_unit: null },
    status: "no_pack",
    observation_count: 1,
    latest_observed_at: "2026-09-10T15:00:00Z",
    ...use,
  };
}

const often = bridge(1, "Harbor Rye", { recipe_count: 4, bought_days: 1, worth_doing: true });
const seldom = bridge(2, "Harbor Spelt", { recipe_count: 0, bought_days: 0, worth_doing: false });

describe("bridges worth doing", () => {
  it("lists them first with why, and the rest under Others", async () => {
    mockApi({
      ...routes(),
      "GET /price-book/needs-bridge": () => jsonResponse(200, { items: [often, seldom] }),
    });
    renderApp("/catalog/bridges");
    const first = await screen.findByRole("table", { name: "Needs a bridge" });
    expect(first).toHaveTextContent("in 4 recipes · bought on 1 day in the last year");
    expect(first).not.toHaveTextContent("Harbor Spelt");
    expect(screen.getByRole("heading", { name: "Others (1)" })).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Others" })).toHaveTextContent("Harbor Spelt");
  });

  it("says so when only others are left", async () => {
    mockApi({
      ...routes(),
      "GET /price-book/needs-bridge": () => jsonResponse(200, { items: [seldom] }),
    });
    renderApp("/catalog/bridges");
    expect(await screen.findByText(/Nothing left that a recipe uses/)).toBeInTheDocument();
    expect(screen.queryByRole("table", { name: "Needs a bridge" })).not.toBeInTheDocument();
  });
});

describe("a pack size from a receipt's review", () => {
  const line = (pack: string | null, unit: string): PurchaseLine => ({
    ...aliasLine,
    resolution: "manual",
    unit,
    product: {
      ...flour,
      pack_qty: pack,
      pack_unit: pack ? "g" : null,
      canonical_unit: "g",
    },
  });
  const review = (l: PurchaseLine) => ({
    ...routes(),
    [`GET ${base}`]: () => jsonResponse(200, { ...receiptPurchase, lines: [l] }),
  });

  it("is offered on a line with none, and saved in place", async () => {
    const user = userEvent.setup();
    const id = flour.id;
    const calls = mockApi({
      ...review(line(null, "each")),
      [`PATCH /products/${id}`]: () => jsonResponse(200, { ...flourProduct, id }),
    });
    renderApp(`/shop${base}`);
    const [offer] = await screen.findAllByRole("button", { name: "Add the pack size" });
    await user.click(offer);
    const form = screen.getByRole("form", { name: /^Pack for/ });
    await user.type(within(form).getByLabelText("Pack quantity"), "500");
    await user.selectOptions(within(form).getByLabelText("Pack unit"), "g");
    await user.click(within(form).getByRole("button", { name: "Save pack" }));
    expect(await screen.findByText("Pack saved.")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({
      pack_qty: "500",
      pack_unit: "g",
    });
  });

  it.each([
    ["has a pack", line("500", "each")],
    ["is priced by weight", line(null, "lb")],
  ])("is not offered when the line %s", async (_why, l) => {
    const calls = mockApi(review(l));
    renderApp(`/shop${base}`);
    await screen.findAllByText(/All-Purpose Flour/);
    await waitFor(() => expect(calls.some((c) => c.path.startsWith("/units"))).toBe(true));
    expect(screen.queryByRole("button", { name: "Add the pack size" })).not.toBeInTheDocument();
  });
});
