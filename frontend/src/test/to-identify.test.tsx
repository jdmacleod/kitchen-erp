import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { ToIdentifyGroup } from "../api/toIdentify";
import { flour, flourProduct, hits, units } from "./catalog-fixtures";
import { chainLocation } from "./geo-fixtures";
import { adminUser, jsonResponse, mockApi, renderApp, type RecordedCall } from "./helpers";
import { receiptPurchaseId } from "./purchase-fixtures";

const group: ToIdentifyGroup = {
  vendor: { id: chainLocation.vendor.id, name: chainLocation.vendor.name },
  raw_text_norm: "RVRBND BREAD FLR",
  line_count: 2,
  lines: [
    {
      line_id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f8202",
      purchase_id: receiptPurchaseId,
      raw_text: "RVRBND BREAD FLR 2KG",
      purchased_at: "2026-09-20T18:05:00Z",
      line_total: "6.50",
      qty: "1",
      unit: "each",
    },
    {
      line_id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f8302",
      purchase_id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f8004",
      raw_text: "RVRBND BREAD FLR 2KG",
      purchased_at: "2026-09-06T17:00:00Z",
      line_total: "6.25",
      qty: "1",
      unit: "each",
    },
  ],
};

function baseRoutes() {
  return {
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok" }),
    "GET /units": () => jsonResponse(200, { items: units }),
    "GET /ingredients": () => jsonResponse(200, { items: [], next_cursor: null }),
    "GET /products/search": (call: RecordedCall) =>
      jsonResponse(200, { items: call.query.get("q")?.includes("flour") ? hits : [] }),
    "GET /to-identify": () => jsonResponse(200, { items: [group] }),
    "POST /to-identify/apply": (call: RecordedCall) =>
      jsonResponse(200, { applied: (call.body as { line_ids?: string[] }).line_ids?.length ?? 2 }),
  };
}

describe("to-identify queue", () => {
  it("applies a chosen product to every line in the group by default", async () => {
    const calls = mockApi(baseRoutes());
    const user = userEvent.setup();
    renderApp("/shop/receipts/identify");

    const card = await screen.findByRole("group", { name: "Millstone Market: RVRBND BREAD FLR" });
    expect(card).toHaveTextContent("2 lines");
    expect(within(card).getByRole("checkbox", { name: "Apply to all 2" })).toBeChecked();
    expect(within(card).getAllByRole("link")[0]).toHaveAttribute(
      "href",
      `/shop/purchases/${receiptPurchaseId}`,
    );

    await user.type(within(card).getByRole("combobox", { name: "Product" }), "flour");
    await user.click(await screen.findByRole("option", { name: /Bread Flour/ }));

    const post = await waitFor(() => {
      const found = calls.find((c) => c.method === "POST" && c.path === "/to-identify/apply");
      expect(found).toBeDefined();
      return found;
    });
    expect(post?.body).toEqual({
      vendor_id: chainLocation.vendor.id,
      raw_text_norm: "RVRBND BREAD FLR",
      product_id: hits[1].id,
    });
    // Named, not just counted: the group has left the list by the time this is
    // read, so "Applied to 2 lines." said nothing about what they matched.
    expect(await screen.findByText(`Matched 2 lines to ${hits[1].name}.`)).toBeInTheDocument();
  });

  it("offers no apply-to-all choice for a group of one line", async () => {
    // Regression: ISSUE-005 — a one-line group offered "Apply to all 1", a choice that changed nothing
    // Found by /qa on 2026-10-13
    const one: ToIdentifyGroup = { ...group, line_count: 1, lines: [group.lines[0]] };
    const calls = mockApi({
      ...baseRoutes(),
      "GET /to-identify": () => jsonResponse(200, { items: [one] }),
    });
    const user = userEvent.setup();
    renderApp("/shop/receipts/identify");
    const card = await screen.findByRole("group", { name: "Millstone Market: RVRBND BREAD FLR" });
    expect(within(card).queryByRole("checkbox")).toBeNull();

    await user.type(within(card).getByRole("combobox", { name: "Product" }), "flour");
    await user.click(await screen.findByRole("option", { name: /Bread Flour/ }));
    const post = await waitFor(() => {
      const found = calls.find((c) => c.method === "POST" && c.path === "/to-identify/apply");
      expect(found).toBeDefined();
      return found;
    });
    expect(post?.body).toEqual({
      vendor_id: chainLocation.vendor.id,
      raw_text_norm: "RVRBND BREAD FLR",
      product_id: hits[1].id,
    });
  });

  it("ignores only the chosen line when apply-to-all is off", async () => {
    const calls = mockApi(baseRoutes());
    const user = userEvent.setup();
    renderApp("/shop/receipts/identify");

    const card = await screen.findByRole("group", { name: "Millstone Market: RVRBND BREAD FLR" });
    await user.click(within(card).getByRole("checkbox", { name: "Apply to all 2" }));
    const only = within(card).getByLabelText("Only this line");
    await user.selectOptions(only, group.lines[1].line_id);
    await user.click(within(card).getByRole("button", { name: "Ignore" }));

    const post = await waitFor(() => {
      const found = calls.find((c) => c.method === "POST" && c.path === "/to-identify/apply");
      expect(found).toBeDefined();
      return found;
    });
    expect(post?.body).toEqual({
      vendor_id: chainLocation.vendor.id,
      raw_text_norm: "RVRBND BREAD FLR",
      ignore: true,
      line_ids: [group.lines[1].line_id],
    });
    expect(await screen.findByText("Applied to 1 line.")).toBeInTheDocument();
  });

  it("starts a new product from the line's wording and offers the ingredient it names", async () => {
    // #88: New product started with an empty name, and every ingredient was typed.
    const second: ToIdentifyGroup = {
      ...group,
      raw_text_norm: "OAT MILK",
      line_count: 1,
      lines: [
        {
          ...group.lines[0],
          line_id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f8402",
          raw_text: "OAT MILK 3.49",
        },
      ],
    };
    const queue = [group, second];
    const calls = mockApi({
      ...baseRoutes(),
      "GET /to-identify": () => jsonResponse(200, { items: queue }),
      "GET /ingredients/in-text": (call: RecordedCall) =>
        jsonResponse(200, {
          items:
            call.query.get("text") === "RVRBND BREAD FLR"
              ? [
                  {
                    kind: "ingredient",
                    id: flour.id,
                    name: flour.name,
                    canonical_unit: flour.canonical_unit,
                    active: true,
                    category: null,
                    category_key: null,
                    matched_spelling: null,
                    exact: true,
                  },
                ]
              : [],
        }),
      "POST /products": () => jsonResponse(201, flourProduct),
      "POST /to-identify/apply": () => {
        queue.shift();
        return jsonResponse(200, { applied: 2 });
      },
    });
    const user = userEvent.setup();
    renderApp("/shop/receipts/identify");

    const card = await screen.findByRole("group", { name: "Millstone Market: RVRBND BREAD FLR" });
    await user.click(within(card).getByRole("button", { name: "New product" }));
    const form = within(card).getByRole("group", { name: "New product" });
    expect(within(form).getByRole("textbox", { name: /^Name/ })).toHaveValue("Rvrbnd bread flr");
    // Offered, not chosen: nothing is picked until the button is pressed.
    const offered = await within(form).findByRole("group", { name: "Named on the receipt line" });
    await user.click(within(offered).getByRole("button", { name: flour.name }));
    expect(within(form).getByTestId("identify-0-new-ingredient-choice")).toHaveTextContent(
      flour.name,
    );
    await user.click(within(form).getByRole("button", { name: "Create product" }));

    await waitFor(() =>
      expect(calls.find((c) => c.method === "POST" && c.path === "/products")?.body).toMatchObject({
        name: "Rvrbnd bread flr",
        ingredient_id: flour.id,
      }),
    );
    // The group is answered and the next one's product box has focus.
    await waitFor(() =>
      expect(
        screen.queryByRole("group", { name: "Millstone Market: RVRBND BREAD FLR" }),
      ).not.toBeInTheDocument(),
    );
    const next = screen.getByRole("group", { name: "Millstone Market: OAT MILK" });
    await waitFor(() =>
      expect(within(next).getByRole("combobox", { name: "Product" })).toHaveFocus(),
    );
  });

  it("says when there is nothing to identify", async () => {
    mockApi({ ...baseRoutes(), "GET /to-identify": () => jsonResponse(200, { items: [] }) });
    renderApp("/shop/receipts/identify");
    expect(await screen.findByText("All lines identified")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to Home" })).toHaveAttribute("href", "/");
  });

  it("offers to remember the group's item code once it is identified, and records it only on a click (2K)", async () => {
    const coded: ToIdentifyGroup = { ...group, code: { scheme: "vendor_sku", value: "88001" } };
    let remembered = 0;
    const calls = mockApi({
      ...baseRoutes(),
      "GET /to-identify": () => jsonResponse(200, { items: remembered === 0 ? [coded] : [] }),
      [`POST /purchases/${receiptPurchaseId}/lines/${group.lines[0].line_id}/remember-code`]:
        () => {
          remembered += 1;
          return jsonResponse(200, {
            scheme: "vendor_sku",
            value: "88001",
            product_id: hits[1].id,
            held: [],
          });
        },
    });
    const user = userEvent.setup();
    renderApp("/shop/receipts/identify");
    const card = await screen.findByRole("group", { name: "Millstone Market: RVRBND BREAD FLR" });
    await user.type(within(card).getByRole("combobox", { name: "Product" }), "flour");
    await user.click(await screen.findByRole("option", { name: /Bread Flour/ }));
    const remember = await screen.findByRole("button", {
      name: `Remember 88001 for ${hits[1].name}`,
    });
    expect(calls.some((c) => c.path.endsWith("/remember-code"))).toBe(false);
    await user.click(remember);
    expect(await screen.findByText(`Remembered 88001 for ${hits[1].name}.`)).toBeInTheDocument();
    expect(remembered).toBe(1);
  });

  it("asks about a printed barcode after the answer, on its own, and saves it on a click (issue 456)", async () => {
    const line = group.lines[0].line_id;
    const coded: ToIdentifyGroup = { ...group, code: { scheme: "vendor_sku", value: "88001" } };
    const remember = `/purchases/${receiptPurchaseId}/lines/${line}/remember-barcode`;
    const calls = mockApi({
      ...baseRoutes(),
      "GET /to-identify": () => jsonResponse(200, { items: [coded] }),
      "POST /to-identify/apply": () =>
        jsonResponse(200, {
          applied: 2,
          barcode_offer: {
            purchase_id: receiptPurchaseId,
            line_id: line,
            barcode: "5012345678900",
          },
        }),
      [`POST ${remember}`]: () =>
        jsonResponse(200, { barcode: "5012345678900", product_id: hits[1].id }),
    });
    const user = userEvent.setup();
    renderApp("/shop/receipts/identify");
    const card = await screen.findByRole("group", { name: "Millstone Market: RVRBND BREAD FLR" });
    await user.type(within(card).getByRole("combobox", { name: "Product" }), "flour");
    await user.click(await screen.findByRole("option", { name: /Bread Flour/ }));
    const ask = await screen.findByRole("button", {
      name: `Remember barcode 5012345678900 for ${hits[1].name}`,
    });
    // Saying no to the store's code leaves the barcode question standing.
    await user.click(screen.getAllByRole("button", { name: "No thanks" })[0]);
    expect(screen.queryByRole("button", { name: /^Remember 88001/ })).not.toBeInTheDocument();
    expect(calls.some((c) => c.path === remember)).toBe(false);
    await user.click(ask);
    expect(
      await screen.findByText(`Remembered barcode 5012345678900 for ${hits[1].name}.`),
    ).toBeInTheDocument();
  });

  it("starts a new product with the printed barcode, which can be cleared (issue 456)", async () => {
    mockApi({
      ...baseRoutes(),
      "GET /ingredients/in-text": () => jsonResponse(200, { items: [] }),
      "GET /to-identify": () =>
        jsonResponse(200, { items: [{ ...group, barcode: "5012345678900" }] }),
    });
    const user = userEvent.setup();
    renderApp("/shop/receipts/identify");
    const card = await screen.findByRole("group", { name: "Millstone Market: RVRBND BREAD FLR" });
    await user.click(within(card).getByRole("button", { name: "New product" }));
    const field = await screen.findByRole("textbox", { name: "Barcode" });
    expect(field).toHaveValue("5012345678900");
    expect(field).toHaveAccessibleDescription(
      "Read from the receipt line. Clear it to leave it out.",
    );
    await user.clear(field);
    expect(field).toHaveValue("");
  });

  it("asks again before remembering a weighed code other wording also prints (#448)", async () => {
    const coded: ToIdentifyGroup = { ...group, code: { scheme: "rw_item", value: "12345" } };
    const sent: unknown[] = [];
    mockApi({
      ...baseRoutes(),
      "GET /to-identify": () => jsonResponse(200, { items: sent.length === 0 ? [coded] : [] }),
      [`POST /purchases/${receiptPurchaseId}/lines/${group.lines[0].line_id}/remember-code`]: (
        call,
      ) => {
        sent.push(call.body);
        if (sent.length === 1) {
          return jsonResponse(409, {
            error: {
              code: "code_shared",
              message: "12345 also reads on 2 lines with other wording.",
              details: { wordings: [{ text: "CTR CHEESE B", lines: 2 }] },
            },
          });
        }
        return jsonResponse(200, {
          scheme: "rw_item",
          value: "12345",
          product_id: hits[1].id,
          held: [
            { purchase_id: receiptPurchaseId, line_id: "held-1", text: "CTR CHEESE B" },
            { purchase_id: receiptPurchaseId, line_id: "held-2", text: "CTR CHEESE B" },
          ],
        });
      },
    });
    const user = userEvent.setup();
    renderApp("/shop/receipts/identify");
    const card = await screen.findByRole("group", { name: "Millstone Market: RVRBND BREAD FLR" });
    await user.type(within(card).getByRole("combobox", { name: "Product" }), "flour");
    await user.click(await screen.findByRole("option", { name: /Bread Flour/ }));
    await user.click(
      await screen.findByRole("button", { name: `Remember 12345 for ${hits[1].name}` }),
    );
    expect(await screen.findByText("CTR CHEESE B")).toBeInTheDocument();
    expect(screen.getByText(/It may name the counter, not the item/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Remember anyway" }));
    expect(
      await screen.findByText(/2 waiting lines read differently, so they stay in To identify/),
    ).toBeInTheDocument();
    expect(sent).toEqual([{ shared_ok: false }, { shared_ok: true }]);
  });
});
