import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { PurchaseLine } from "../api/purchases";
import { units } from "./catalog-fixtures";
import { chainLocation, marketLocation } from "./geo-fixtures";
import { adminUser, jsonResponse, mockApi, renderApp } from "./helpers";
import { aliasLine, receiptPurchase, receiptPurchaseId } from "./purchase-fixtures";

// 2K, criterion 72 in review: a line identified by hand that carries an item
// code offers "Remember {code} for {product}", and only a click records it.

const base = `/purchases/${receiptPurchaseId}`;

describe("remembering an item code in review", () => {
  it("offers the code once the line has a product, and records it on a click", async () => {
    const chosen: PurchaseLine = {
      ...aliasLine,
      resolution: "manual",
      raw_text: "88001 WHOLE MILK GAL 4.29",
      code_offer: { scheme: "vendor_sku", value: "88001" },
    };
    let remembered = 0;
    mockApi({
      "GET /auth/me": () => jsonResponse(200, adminUser),
      "GET /health": () => jsonResponse(200, { status: "ok" }),
      "GET /units": () => jsonResponse(200, { items: units }),
      "GET /vendor-locations": () => jsonResponse(200, { items: [chainLocation, marketLocation] }),
      "GET /ingest-jobs": () => jsonResponse(200, { items: [] }),
      "GET /ingredients": () => jsonResponse(200, { items: [], next_cursor: null }),
      [`GET ${base}`]: () => jsonResponse(200, { ...receiptPurchase, lines: [chosen] }),
      [`POST ${base}/lines/${chosen.id}/remember-code`]: () => {
        remembered += 1;
        return jsonResponse(200, {
          scheme: "vendor_sku",
          value: "88001",
          product_id: aliasLine.product!.id,
          held: [],
        });
      },
    });
    const user = userEvent.setup();
    renderApp(`/shop${base}`);
    const buttons = await screen.findAllByRole("button", {
      name: /Remember 88001 for .*All-Purpose Flour/,
    });
    expect(remembered).toBe(0);
    await user.click(buttons[0]);
    await waitFor(() => expect(remembered).toBe(1));
  });

  it("leaves a shared weighed code unremembered when the person says not to (#448)", async () => {
    const chosen: PurchaseLine = {
      ...aliasLine,
      resolution: "manual",
      raw_text: "CTR CHEESE A",
      code_offer: { scheme: "rw_item", value: "12345" },
    };
    let asked = 0;
    mockApi({
      "GET /auth/me": () => jsonResponse(200, adminUser),
      "GET /health": () => jsonResponse(200, { status: "ok" }),
      "GET /units": () => jsonResponse(200, { items: units }),
      "GET /vendor-locations": () => jsonResponse(200, { items: [chainLocation, marketLocation] }),
      "GET /ingest-jobs": () => jsonResponse(200, { items: [] }),
      "GET /ingredients": () => jsonResponse(200, { items: [], next_cursor: null }),
      [`GET ${base}`]: () => jsonResponse(200, { ...receiptPurchase, lines: [chosen] }),
      [`POST ${base}/lines/${chosen.id}/remember-code`]: () => {
        asked += 1;
        return jsonResponse(409, {
          error: {
            code: "code_shared",
            message: "12345 also reads on 1 line with other wording.",
            details: { wordings: [{ text: "CTR CHEESE B", lines: 1 }] },
          },
        });
      },
    });
    const user = userEvent.setup();
    renderApp(`/shop${base}`);
    const [button] = await screen.findAllByRole("button", { name: /Remember 12345 for/ });
    await user.click(button);
    const [skip] = await screen.findAllByRole("button", { name: "Don't remember" });
    expect(screen.getAllByText(/\(1 line\)/).length).toBeGreaterThan(0);
    await user.click(skip);
    expect(asked).toBe(1);
  });

  it("still says which waiting lines were left once the offer has gone (#448)", async () => {
    const chosen: PurchaseLine = {
      ...aliasLine,
      resolution: "manual",
      raw_text: "CTR CHEESE A",
      code_offer: { scheme: "rw_item", value: "12345" },
    };
    let remembered = false;
    mockApi({
      "GET /auth/me": () => jsonResponse(200, adminUser),
      "GET /health": () => jsonResponse(200, { status: "ok" }),
      "GET /units": () => jsonResponse(200, { items: units }),
      "GET /vendor-locations": () => jsonResponse(200, { items: [chainLocation, marketLocation] }),
      "GET /ingest-jobs": () => jsonResponse(200, { items: [] }),
      "GET /ingredients": () => jsonResponse(200, { items: [], next_cursor: null }),
      // Once the code is known, the line no longer offers it.
      [`GET ${base}`]: () =>
        jsonResponse(200, {
          ...receiptPurchase,
          lines: [remembered ? { ...chosen, code_offer: null } : chosen],
        }),
      [`POST ${base}/lines/${chosen.id}/remember-code`]: () => {
        remembered = true;
        return jsonResponse(200, {
          scheme: "rw_item",
          value: "12345",
          product_id: aliasLine.product?.id ?? "",
          held: [{ purchase_id: "other", line_id: "held-1", text: "CTR CHEESE B" }],
        });
      },
    });
    const user = userEvent.setup();
    renderApp(`/shop${base}`);
    const [button] = await screen.findAllByRole("button", { name: /Remember 12345 for/ });
    await user.click(button);
    expect((await screen.findAllByText(/1 waiting line reads differently/)).length).toBeGreaterThan(
      0,
    );
  });
});

describe("remembering a barcode a line prints (issue 456)", () => {
  const routesFor = (line: PurchaseLine) => ({
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok" }),
    "GET /units": () => jsonResponse(200, { items: units }),
    "GET /vendor-locations": () => jsonResponse(200, { items: [chainLocation, marketLocation] }),
    "GET /ingest-jobs": () => jsonResponse(200, { items: [] }),
    "GET /ingredients": () => jsonResponse(200, { items: [], next_cursor: null }),
    [`GET ${base}`]: () => jsonResponse(200, { ...receiptPurchase, lines: [line] }),
  });
  const printed: PurchaseLine = { ...aliasLine, resolution: "manual", barcode: "5012345678900" };

  it("asks once the product has none, and saves it only on the click", async () => {
    let remembered = 0;
    mockApi({
      ...routesFor({ ...printed, barcode_offered: true }),
      [`POST ${base}/lines/${printed.id}/remember-barcode`]: () => {
        remembered += 1;
        return jsonResponse(200, { barcode: "5012345678900", product_id: aliasLine.product?.id });
      },
    });
    const user = userEvent.setup();
    renderApp(`/shop${base}`);
    const [button] = await screen.findAllByRole("button", {
      name: /Remember barcode 5012345678900 for .*All-Purpose Flour/,
    });
    expect(remembered).toBe(0);
    await user.click(button);
    await waitFor(() => expect(remembered).toBe(1));
  });

  it("asks nothing when the product has a barcode already", async () => {
    mockApi(routesFor(printed));
    renderApp(`/shop${base}`);
    await screen.findAllByText(/All-Purpose Flour/);
    expect(screen.queryByRole("button", { name: /Remember barcode/ })).not.toBeInTheDocument();
  });
});
