import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { PriceChangeRow } from "../api/proposals";
import {
  adminUser,
  errorResponse,
  jsonResponse,
  mockApi,
  renderApp,
  type RecordedCall,
} from "./helpers";

// Posted prices waiting on a person (04, 2N; issue 591).

const minutesAgo = (n: number) => new Date(Date.now() - n * 60_000).toISOString();
const vendor = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9d23";
const harbour = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9d24";
const hill = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9d25";
const seen = (id: string, amount: string) => ({
  id,
  amount,
  qty: "1",
  unit: "each",
  is_promo: false,
  seen_at: minutesAgo(60),
});
const oats: PriceChangeRow = {
  product_id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9d22",
  product_name: "Rolled oats tin",
  product_brand: "Fellside",
  vendor_id: vendor,
  vendor_name: "Juniper Market",
  canonical_url: "https://shop.example.test/p/oats",
  was_amount: "2.8900",
  was_qty: "1",
  was_unit: "each",
  was_at: minutesAgo(9000),
  was_promo: false,
  price_changed: true,
  vendor_location_id: harbour,
  changes: [seen("oats-1", "3.0900"), seen("oats-2", "3.1900")],
  reasons: [],
};
const jam: PriceChangeRow = {
  ...oats,
  product_id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9d32",
  product_name: "Plum jam",
  product_brand: null,
  was_amount: null,
  was_qty: null,
  was_unit: null,
  was_at: null,
  vendor_location_id: null,
  changes: [seen("jam-1", "4.5000")],
  reasons: ["no_earlier_price", "no_store"],
};
const location = (id: string, name: string) => ({
  id,
  name,
  vendor: { id: vendor, name: "Juniper Market", kind: "chain", price_scope: "chain" },
});

function open(rows: () => PriceChangeRow[], decided: () => Response) {
  const calls = mockApi({
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok" }),
    "GET /inbox": () =>
      jsonResponse(200, { items: [], reading: { count: 0, oldest_at: null, stalled: false } }),
    "GET /listing-price-changes/rows": () => jsonResponse(200, { items: rows() }),
    "GET /vendor-locations": () =>
      jsonResponse(200, {
        items: [location(harbour, "Juniper Market Harbour"), location(hill, "Juniper Market Hill")],
        next_cursor: null,
      }),
    "POST /listing-price-changes/decide": decided,
  });
  renderApp("/catalog/products/posted-prices");
  return calls;
}
const sent = (calls: RecordedCall[]) =>
  calls.filter((c) => c.path === "/listing-price-changes/decide").map((c) => c.body);

describe("posted prices", () => {
  it("records the ordinary changes in one step, at the store shown, and says what is left", async () => {
    let done = false;
    const calls = open(
      () => (done ? [jam] : [oats, jam]),
      () => {
        done = true;
        return jsonResponse(200, { decided: 2, skipped: [] });
      },
    );
    const user = userEvent.setup();
    const list = await screen.findByRole("list", { name: "Ordinary changes" });
    expect(within(list).getByRole("link", { name: "Fellside Rolled oats tin" })).toBeVisible();
    expect(within(list).getByText(/last recorded \$2\.89/)).toBeInTheDocument();
    const each = within(list).getByRole("list", {
      name: "Prices seen for Fellside Rolled oats tin",
    });
    expect(
      within(each)
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual([expect.stringContaining("$3.09"), expect.stringContaining("$3.19")]);
    const store = within(list).getByLabelText("Store to record Fellside Rolled oats tin at");
    await waitFor(() => expect(store).toHaveValue(harbour));
    await user.selectOptions(store, hill);
    // Only the ordinary row's changes: the other is worth a look first.
    await user.click(screen.getByRole("button", { name: "Record 2 prices" }));
    expect(await screen.findByTestId("notice")).toHaveTextContent(
      "Recorded 2 prices. 1 is worth a look.",
    );
    expect(sent(calls)).toEqual([
      {
        action: "record",
        changes: [
          { id: "oats-1", vendor_location_id: hill },
          { id: "oats-2", vendor_location_id: hill },
        ],
      },
    ]);
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: /^Record \d/ })).not.toBeInTheDocument(),
    );
  });

  it("says why a row is worth a look and records it by itself once a store is chosen", async () => {
    let done = false;
    const calls = open(
      () => (done ? [] : [jam]),
      () => {
        done = true;
        return jsonResponse(200, { decided: 1, skipped: [] });
      },
    );
    const user = userEvent.setup();
    const list = await screen.findByRole("list", { name: "Worth a look" });
    expect(
      within(list).getByText("No earlier price to compare with. No store known: choose one."),
    ).toBeInTheDocument();
    const record = within(list).getByRole("button", { name: "Record Plum jam" });
    expect(record).toBeDisabled();
    await within(list).findByRole("option", { name: "Juniper Market Hill" });
    await user.selectOptions(within(list).getByLabelText("Store to record Plum jam at"), hill);
    await user.click(record);
    expect(await screen.findByText("No posted prices waiting")).toBeInTheDocument();
    expect(sent(calls)).toEqual([
      { action: "record", changes: [{ id: "jam-1", vendor_location_id: hill }] },
    ]);
  });

  it("names a change that could not be recorded, and shows a failure as an error", async () => {
    let failing = false;
    open(
      () => [oats],
      () =>
        failing
          ? errorResponse(500, "internal", "Something went wrong.")
          : jsonResponse(200, {
              decided: 1,
              skipped: [
                {
                  id: "oats-2",
                  product_name: "Rolled oats tin",
                  code: "already_decided",
                  message: "This price change was already decided.",
                },
              ],
            }),
    );
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Record 2 prices" }));
    expect(await screen.findByTestId("notice")).toHaveTextContent(
      "Recorded 1 price. 1 left out. Rolled oats tin: This price change was already decided.",
    );
    failing = true;
    await user.click(
      await screen.findByRole("button", { name: "Reject Fellside Rolled oats tin" }),
    );
    expect(await screen.findByText("Something went wrong.")).toBeInTheDocument();
  });
});

describe("posted prices that only went on or off sale", () => {
  it("keeps an unchanged price that went on sale apart from the real changes", async () => {
    const rye: PriceChangeRow = {
      ...oats,
      product_id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9d42",
      product_name: "Rye flakes",
      price_changed: false,
      changes: [{ ...seen("rye-1", "2.8900"), is_promo: true }],
    };
    const noStore: PriceChangeRow = {
      ...rye,
      product_id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9d43",
      product_name: "Spelt flakes",
      was_promo: true,
      vendor_location_id: null,
      changes: [seen("spelt-1", "2.8900")],
      reasons: ["no_store"],
    };
    const calls = open(
      () => [oats, rye, noStore],
      () => jsonResponse(200, { decided: 1, skipped: [] }),
    );
    const user = userEvent.setup();
    const list = await screen.findByRole("list", { name: "Same price, sale changed" });
    expect(screen.getByRole("heading", { name: "Ordinary changes (1)" })).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Same price, sale changed (2)" }),
    ).toBeInTheDocument();
    expect(within(list).getByText("on sale")).toBeInTheDocument();
    expect(within(list).getByText("not on sale")).toBeInTheDocument();
    // The main button counts the real changes only.
    expect(screen.getByRole("button", { name: "Record 2 prices" })).toBeInTheDocument();
    // The one with no store known waits for a person to choose it.
    await user.click(screen.getByRole("button", { name: "Record this one" }));
    await waitFor(() =>
      expect(sent(calls)).toEqual([
        { action: "record", changes: [{ id: "rye-1", vendor_location_id: harbour }] },
      ]),
    );
  });
});

describe("more posted prices than one request takes", () => {
  it("sends them in groups and answers as one", async () => {
    const many = Array.from({ length: 501 }, (_, i) => seen(`oats-${i}`, "3.0900"));
    let asked = 0;
    const calls = open(
      () => (asked >= 2 ? [] : [{ ...oats, changes: many }]),
      () => {
        asked += 1;
        return jsonResponse(200, { decided: asked === 1 ? 500 : 1, skipped: [] });
      },
    );
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Record 501 prices" }));
    expect(await screen.findByTestId("notice")).toHaveTextContent("Recorded 501 prices.");
    const groups = sent(calls) as { changes: { id: string }[] }[];
    expect(groups.map((g) => g.changes.length)).toEqual([500, 1]);
    expect(groups[1].changes[0].id).toBe("oats-500");
  });
});
