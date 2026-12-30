import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { UnconfirmedValue } from "../api/unconfirmedBridges";
import { flour } from "./catalog-fixtures";
import {
  adminUser,
  jsonResponse,
  mockApi,
  renderApp,
  type RecordedCall,
  type RouteHandler,
} from "./helpers";

// Invented values for the unconfirmed list on Needs a bridge (issue 356).
const lemonsId = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f8a01";
const honeyId = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f8a02";
const measureId = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f8b01";
const productId = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f8c01";

const items: UnconfirmedValue[] = [
  {
    kind: "measure",
    id: measureId,
    ingredient_id: lemonsId,
    ingredient_name: "lemons",
    canonical_unit: "g",
    product_name: null,
    label: "tbsp juice",
    value: "0.33",
    source: "usda",
    g_per_ml: "0.0223",
    problem: "One tbsp juice at 0.33 g would be 0.022 g/ml, lighter than any food.",
  },
  {
    kind: "density",
    id: honeyId,
    ingredient_id: honeyId,
    ingredient_name: "honey",
    canonical_unit: "g",
    product_name: null,
    label: null,
    value: "1.42000",
    source: "usda",
    g_per_ml: "1.42",
    problem: null,
  },
  {
    kind: "product_density",
    id: productId,
    ingredient_id: honeyId,
    ingredient_name: "honey",
    canonical_unit: "g",
    product_name: "Tarn clover honey",
    label: null,
    value: "1.38",
    source: "label",
    g_per_ml: "1.38",
    problem: null,
  },
];

function routes(state: { items: UnconfirmedValue[] }, extra: Record<string, RouteHandler> = {}) {
  return {
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok" }),
    "GET /price-book/needs-bridge": () => jsonResponse(200, { items: [] }),
    "GET /usda/review": () =>
      jsonResponse(200, { loaded: true, release_date: "2026-04-30", groups: [] }),
    "GET /bridges/unconfirmed": () => jsonResponse(200, { items: state.items }),
    ...extra,
  };
}

describe("Unconfirmed values on Needs a bridge (issue 356)", () => {
  it("lists every unconfirmed value, the implausible one first with its reason", async () => {
    mockApi(routes({ items }));
    renderApp("/catalog/bridges");
    const rows = await screen.findAllByTestId("unconfirmed-value");
    expect(screen.getByRole("heading", { name: "Unconfirmed values" })).toBeInTheDocument();
    expect(
      screen.getByText(
        /3 values were saved without a check\..* 1 looks wrong and is listed first\./,
      ),
    ).toBeInTheDocument();
    expect(rows[0]).toHaveTextContent(
      "lemons · Measure: 1 tbsp juice = 0.33 g (0.0223 g/ml) · from USDA",
    );
    expect(rows[0]).toHaveTextContent("lighter than any food");
    expect(rows[1]).toHaveTextContent("honey · Density: 1.42 g/ml · from USDA");
    expect(rows[2]).toHaveTextContent(
      "honey · Density of Tarn clover honey: 1.38 g/ml · from a label",
    );
  });

  it("shows nothing when every value is confirmed", async () => {
    mockApi(routes({ items: [] }));
    renderApp("/catalog/bridges");
    expect(await screen.findByText("Every price is normalized")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Unconfirmed values" })).not.toBeInTheDocument();
  });

  it("confirms a value, and it leaves the list without a reload", async () => {
    const state = { items };
    const posts: RecordedCall[] = [];
    mockApi(
      routes(state, {
        [`POST /ingredients/${honeyId}/density/confirm`]: (call) => {
          posts.push(call);
          state.items = items.filter((v) => v.kind !== "density");
          return jsonResponse(200, { ...flour, id: honeyId, name: "honey" });
        },
      }),
    );
    const user = userEvent.setup();
    renderApp("/catalog/bridges");
    await user.click(
      await screen.findByRole("button", { name: "Confirm density 1.42 g/ml for honey" }),
    );
    await waitFor(() => expect(screen.getAllByTestId("unconfirmed-value")).toHaveLength(2));
    expect(posts).toHaveLength(1);
    expect(await screen.findByTestId("notice")).toHaveTextContent(
      "Confirmed the density for honey.",
    );
  });

  it("saves an edit from a label and confirms it in one step", async () => {
    const calls: RecordedCall[] = [];
    const ok = (call: RecordedCall) => (calls.push(call), jsonResponse(200, {}));
    mockApi(
      routes(
        { items },
        { [`PATCH /measures/${measureId}`]: ok, [`POST /measures/${measureId}/confirm`]: ok },
      ),
    );
    const user = userEvent.setup();
    renderApp("/catalog/bridges");
    await user.click(
      await screen.findByRole("button", { name: "Edit measure 1 tbsp juice = 0.33 g for lemons" }),
    );
    const field = screen.getByLabelText("g in 1 tbsp juice");
    await user.clear(field);
    await user.type(field, "15");
    await user.click(screen.getByRole("button", { name: "Save and confirm" }));
    await waitFor(() => expect(calls).toHaveLength(2));
    expect(calls.map((c) => `${c.method} ${c.path}`)).toEqual([
      `PATCH /measures/${measureId}`,
      `POST /measures/${measureId}/confirm`,
    ]);
    expect(calls[0].body).toEqual({ canonical_qty: "15", source: "label" });
  });

  it("deletes each kind through its own route", async () => {
    const calls: RecordedCall[] = [];
    const ok = (call: RecordedCall) => (calls.push(call), jsonResponse(200, {}));
    mockApi(
      routes(
        { items },
        {
          [`DELETE /measures/${measureId}`]: (call) => (
            calls.push(call),
            new Response(null, { status: 204 })
          ),
          [`PATCH /ingredients/${honeyId}`]: ok,
          [`PATCH /products/${productId}`]: ok,
        },
      ),
    );
    const user = userEvent.setup();
    renderApp("/catalog/bridges");
    const rows = await screen.findAllByTestId("unconfirmed-value");
    for (const row of rows) {
      await user.click(within(row).getByRole("button", { name: /^Delete / }));
    }
    await waitFor(() => expect(calls).toHaveLength(3));
    expect(calls.map((c) => [`${c.method} ${c.path}`, c.body])).toEqual([
      [`DELETE /measures/${measureId}`, undefined],
      [`PATCH /ingredients/${honeyId}`, { clear_density: true }],
      [`PATCH /products/${productId}`, { clear_density_override: true }],
    ]);
  });
});

describe("Confirm all for one ingredient", () => {
  it("confirms an ingredient's plausible values together, product densities aside", async () => {
    const cup: UnconfirmedValue = {
      ...items[1],
      kind: "measure",
      id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f8b02",
      label: "cup",
      value: "340",
      g_per_ml: "1.44",
    };
    const state = { items: [...items, cup] };
    const calls = mockApi(
      routes(state, {
        [`POST /ingredients/${honeyId}/bridges/confirm`]: () => {
          state.items = [items[0], items[2]];
          return jsonResponse(200, { confirmed: 2 });
        },
      }),
    );
    const user = userEvent.setup();
    renderApp("/catalog/bridges");
    await screen.findAllByTestId("unconfirmed-value");
    // The lemons measure looks wrong, so it gets no Confirm all; honey's two do.
    expect(screen.getAllByRole("button", { name: /^Confirm all/ })).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: "Confirm all 2 for honey" }));
    expect(calls.some((c) => c.path === `/ingredients/${honeyId}/bridges/confirm`)).toBe(true);
    expect(await screen.findByText("Confirmed 2 values for honey.")).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByTestId("unconfirmed-value")).toHaveLength(2));
  });
});

describe("working the unconfirmed queue from the keyboard (#593)", () => {
  it("moves focus to the next row's Confirm once the value has gone", async () => {
    // Confirm removed the row and focus fell back to the page body, so the next
    // one had to be found with the mouse — the same fault as Tidy the catalog.
    const state = { items: [...items] };
    const user = userEvent.setup();
    mockApi(
      routes(state, {
        [`POST /measures/${measureId}/confirm`]: () => {
          state.items = state.items.filter((v) => v.id !== measureId);
          return jsonResponse(200, { confirmed: 1 });
        },
      }),
    );
    renderApp("/catalog/bridges");

    const rows = await screen.findAllByTestId("unconfirmed-value");
    expect(rows).toHaveLength(3);
    await user.click(within(rows[0]).getByRole("button", { name: /^Confirm measure/ }));

    await waitFor(() => expect(screen.getAllByTestId("unconfirmed-value")).toHaveLength(2));
    const remaining = screen.getAllByTestId("unconfirmed-value");
    expect(within(remaining[0]).getByRole("button", { name: /^Confirm/ })).toHaveFocus();
  });
});

describe("the jump links land on the section they name (#593)", () => {
  it("waits for the sections above before scrolling to #unconfirmed", async () => {
    // Unconfirmed values is the last section; the products list and the USDA
    // suggestions are above it and are far longer. Scrolling when this section's
    // own data arrives lands correctly for a moment and is then undone, because
    // the page grows above it and carries it down.
    let releaseProducts: (r: Response) => void = () => undefined;
    const products = new Promise<Response>((resolve) => {
      releaseProducts = resolve;
    });
    // jsdom has no scrollIntoView.
    const scrolled = vi.fn();
    Element.prototype.scrollIntoView = scrolled;

    mockApi(routes({ items }, { "GET /price-book/needs-bridge": () => products }));
    renderApp("/catalog/bridges#unconfirmed");

    // The section asked for is on the page...
    await screen.findAllByTestId("unconfirmed-value");
    // ...but the list above it has not arrived, so nothing has scrolled yet.
    expect(scrolled).not.toHaveBeenCalled();

    releaseProducts(jsonResponse(200, { items: [] }));
    await waitFor(() => expect(scrolled).toHaveBeenCalled());
  });

  it("waits for the USDA suggestions before scrolling to #products", async () => {
    // The same fault one section up: USDA review sits above the products table.
    let releaseUsda: (r: Response) => void = () => undefined;
    const usda = new Promise<Response>((resolve) => {
      releaseUsda = resolve;
    });
    const scrolled = vi.fn();
    Element.prototype.scrollIntoView = scrolled;

    mockApi(routes({ items: [] }, { "GET /usda/review": () => usda }));
    renderApp("/catalog/bridges#products");

    // Wait for the products list itself to have arrived — the region renders
    // while it is still pending, so its presence proves nothing. With the old
    // effect, this is the moment the scroll was taken.
    await screen.findByText("Every price is normalized");
    expect(scrolled).not.toHaveBeenCalled();

    releaseUsda(jsonResponse(200, { loaded: true, release_date: "2026-04-30", groups: [] }));
    await waitFor(() => expect(scrolled).toHaveBeenCalled());
  });
});
