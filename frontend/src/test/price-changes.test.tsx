import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { PriceChanges, PriceChangeTrend, RepeatPurchase } from "../api/priceChanges";
import { footnote, signedMoney, storeSentence, totalSentence } from "../lib/priceChangeWords";
import { adminUser, jsonResponse, mockApi, renderApp, type RouteHandler } from "./helpers";
import { quietInbox } from "./recipe-fixtures";

// Price changes since last time (20, 2Y-1; UI-10.1, UI-10.2). Invented products and stores.

const oats: RepeatPurchase = {
  id: "c-oats",
  product: {
    id: "p-oats",
    name: "Rolled oats",
    brand: null,
    ingredient_id: "i-oats",
    ingredient_name: "oats",
  },
  group: "more",
  now: {
    purchase_id: "b-2",
    purchased_at: "2026-11-20T18:00:00Z",
    store_name: "Lantern Market",
    paid: "8.8000",
    qty: "2",
    unit: "lb",
    unit_price: "4.40",
    display_unit: "lb",
  },
  last: {
    purchase_id: "b-1",
    purchased_at: "2026-10-02T18:00:00Z",
    store_name: "Harbor Foods — Pier",
    paid: "4.0000",
    qty: "1",
    unit: "lb",
    unit_price: "4.00",
    display_unit: "lb",
  },
  effect: "0.8000",
  ratio: "1.1000",
  same_store: false,
  sale_now: false,
  sale_then: true,
};
const peppers: RepeatPurchase = {
  ...oats,
  id: "c-peppers",
  product: { ...oats.product, id: "p-peppers", name: "Red peppers" },
  group: "not_compared",
  now: {
    ...oats.now,
    purchase_id: "b-4",
    qty: null,
    unit: null,
    unit_price: null,
    display_unit: null,
  },
  effect: null,
  ratio: null,
  sale_then: false,
};
const flour: RepeatPurchase = {
  ...oats,
  id: "c-flour",
  product: { ...oats.product, id: "p-flour", name: "Bread flour" },
  group: "check",
  effect: "36.0000",
  ratio: "10.0000",
  sale_then: false,
};

const full: PriceChanges = {
  period: { from: "2025-12-31", to: "2026-12-30" },
  counts: { more: 38, same: 57, less: 25, check: 3, not_compared: 4, too_old: 11, alcohol: 2 },
  total: { effect: "21.4000", cost_last_time: "1126.0000", percent: "1.90" },
  min_for_totals: 30,
  by_store: {
    same_store: { more: 30, same: 50, less: 20, effect: "18.1000" },
    other_store: { more: 8, same: 7, less: 5, effect: "3.3000" },
  },
  coverage: "0.6204",
  movers: [oats],
  cpi: null,
};
const none = { more: 0, same: 0, less: 0, check: 0, not_compared: 0, too_old: 0, alcohol: 0 };
const noStores = {
  same_store: { more: 0, same: 0, less: 0, effect: null },
  other_store: { more: 0, same: 0, less: 0, effect: null },
};

const quarter = (from: string, to: string, more = 0, same = 0, less = 0) => ({
  from,
  to,
  more,
  same,
  less,
});
const trend: PriceChangeTrend = {
  min_for_bar: 10,
  quarters: [
    quarter("2025-01-01", "2025-03-31"),
    quarter("2025-04-01", "2025-06-30", 3, 3, 3),
    quarter("2025-07-01", "2025-09-30", 4, 3, 3),
    quarter("2025-10-01", "2025-12-31", 10, 29, 1),
    quarter("2026-01-01", "2026-03-31", 0, 12, 0),
    quarter("2026-04-01", "2026-06-30", 6, 12, 6),
    quarter("2026-07-01", "2026-09-30", 9, 15, 6),
    quarter("2026-10-01", "2026-12-31", 5, 5, 2),
  ],
};

function mount(body: PriceChanges | RouteHandler, items?: RouteHandler, path = "") {
  const calls = mockApi({
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /inbox": () => jsonResponse(200, quietInbox),
    "GET /price-changes": typeof body === "function" ? body : () => jsonResponse(200, body),
    "GET /price-changes/trend": () => jsonResponse(200, trend),
    "GET /price-changes/items":
      items ??
      ((call) => {
        const group = new URL(call.path, "http://x").searchParams.get("group");
        const rows = [oats, peppers, flour].filter((r) => !group || r.group === group);
        return jsonResponse(200, { items: rows, next_cursor: null });
      }),
  });
  renderApp(`/shop/price-changes${path}`);
  return calls;
}

describe("Price changes", () => {
  it("says what was bought again, what moved most, what to check and what was left out", async () => {
    mount(full);
    expect(await screen.findByRole("heading", { level: 1, name: "Price changes" })).toBeVisible();
    expect(await screen.findByText(/120 bought again/)).toHaveTextContent(
      "120 bought again: 38 cost more, 57 about the same, 25 cost less.",
    );
    expect(
      screen.getByText("You paid $21 more than at last time's prices (+1.9%)."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("$18 of that at the same store, $3 from buying somewhere else."),
    ).toBeInTheDocument();
    const movers = within(screen.getByRole("list", { name: "What moved most" }));
    expect(movers.getByRole("link", { name: "Rolled oats" })).toHaveAttribute(
      "href",
      "/catalog/products/p-oats",
    );
    expect(movers.getByText("+$0.80")).toBeInTheDocument();
    expect(movers.getByText("$4.40/lb")).toBeInTheDocument();
    expect(movers.getByText("$4.00/lb")).toBeInTheDocument();
    expect(movers.getAllByText("on sale")).toHaveLength(1);
    expect(screen.getByText(/^3 prices more than doubled or halved/)).toBeInTheDocument();
    const check = within(await screen.findByRole("list", { name: "Prices to check" }));
    // Both purchases are a tap away, where a wrong quantity can be corrected.
    expect(
      check
        .getAllByRole("link", { name: /Bread flour, bought/ })
        .map((l) => l.getAttribute("href")),
    ).toEqual(["/shop/purchases/b-2", "/shop/purchases/b-1"]);
    // A price to check adds nothing to the totals, so its row shows no amount.
    expect(check.queryByText("+$36.00")).toBeNull();
    expect(
      screen.getByText(
        "Covers 62% of grocery spending in this period. Left out: 4 that couldn't be compared, 11 last bought over two years ago, 2 alcohol.",
      ),
    ).toBeInTheDocument();
  });

  it("filters the list from a count, and keeps the filter in the controls", async () => {
    const calls = mount(full);
    const user = userEvent.setup();
    const list = await screen.findByRole("list", { name: "Everything bought again" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(3);
    // A purchase whose lines don't add up shows what was paid instead of a unit price.
    expect(within(list).getByText("$8.80")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "38 cost more" }));
    expect(screen.getByRole("heading", { name: "Everything bought again" })).toHaveFocus();
    expect(screen.getByLabelText("Show")).toHaveValue("more");
    await user.click(await screen.findByRole("button", { name: "Another store" }));
    expect(screen.getByLabelText("Show")).toHaveValue("more");
    await screen.findByRole("list", { name: "Everything bought again" });
    const asked = calls
      .map((c) => new URL(c.path, "http://x"))
      .filter((u) => u.pathname.endsWith("/items"))
      .map((u) => u.search);
    expect(asked).toContain("?group=more&store=other");
  });
});

describe("Price changes with little to show", () => {
  it("shows the counts and says how many more a total needs", async () => {
    mount({
      ...full,
      counts: { ...none, more: 7, same: 4, less: 1 },
      total: null,
      by_store: {
        same_store: { more: 6, same: 4, less: 1, effect: null },
        other_store: { more: 1, same: 0, less: 0, effect: null },
      },
    });
    expect(
      await screen.findByText("Totals appear after 30 repeat purchases. You have 12."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/You paid/)).toBeNull();
    expect(screen.queryByText(/somewhere else/)).toBeNull();
    expect(screen.queryByRole("heading", { name: "Prices to check" })).toBeNull();
  });

  it("still shows the prices to check and the reasons when none could be counted", async () => {
    mount({
      ...full,
      counts: { ...none, check: 1, not_compared: 1 },
      total: null,
      by_store: noStores,
      coverage: "0.0000",
      movers: [],
    });
    expect(await screen.findByRole("heading", { name: "Nothing to total yet" })).toBeVisible();
    expect(screen.queryByRole("heading", { name: "What moved most" })).toBeNull();
    expect(await screen.findByRole("list", { name: "Prices to check" })).toBeInTheDocument();
    expect(await screen.findByRole("list", { name: "Everything bought again" })).toBeVisible();
    expect(screen.getByText(/Left out: 1 that couldn't be compared\./)).toBeVisible();
  });

  it("says so when nothing has been bought twice", async () => {
    mount({
      ...full,
      counts: { ...none, alcohol: 2 },
      total: null,
      by_store: noStores,
      movers: [],
    });
    expect(
      await screen.findByText("Nothing bought again in the last 12 months."),
    ).toBeInTheDocument();
    expect(screen.getByText(/Left out: 2 alcohol\./)).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Everything bought again" })).toBeNull();
  });

  it("shows a failure as an error with a way to try again, never as empty", async () => {
    let failing = true;
    mount(() =>
      failing
        ? jsonResponse(422, { error: { code: "bad", message: "The service is down." } })
        : jsonResponse(200, full),
    );
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Couldn't load the price changes");
    expect(screen.queryByText("Nothing bought again in the last 12 months.")).toBeNull();
    failing = false;
    await userEvent.setup().click(within(alert).getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(/120 bought again/)).toBeInTheDocument();
  });

  it("keeps the loaded rows when the next page fails", async () => {
    mount({ ...full, counts: { ...full.counts, check: 0 } }, (call) =>
      call.path.includes("cursor=")
        ? jsonResponse(422, { error: { code: "bad", message: "No." } })
        : jsonResponse(200, { items: [oats], next_cursor: "more" }),
    );
    await userEvent.setup().click(await screen.findByRole("button", { name: "Load more" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load more");
    expect(screen.getByRole("list", { name: "Everything bought again" })).toBeInTheDocument();
  });

  it("shows a failed refresh of an empty filter as an error, not as empty", async () => {
    let failing = false;
    mount({ ...full, counts: { ...full.counts, check: 0 } }, (call) => {
      if (!call.path.includes("group=less")) {
        return jsonResponse(200, { items: [oats], next_cursor: null });
      }
      return failing
        ? jsonResponse(422, { error: { code: "bad", message: "No." } })
        : jsonResponse(200, { items: [], next_cursor: null });
    });
    const user = userEvent.setup();
    await screen.findByRole("list", { name: "Everything bought again" });
    await user.selectOptions(screen.getByLabelText("Show"), "less");
    expect(await screen.findByText("Nothing here with these filters.")).toBeInTheDocument();
    failing = true;
    await user.selectOptions(screen.getByLabelText("Show"), "");
    await screen.findByRole("list", { name: "Everything bought again" });
    await user.selectOptions(screen.getByLabelText("Show"), "less");
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load this list");
    expect(screen.queryByText("Nothing here with these filters.")).toBeNull();
  });

  it("never calls it inflation, a rate or an index, and colours no rise or fall", async () => {
    mount(full);
    const list = await screen.findByRole("list", { name: "What moved most" });
    await screen.findByRole("list", { name: "Everything bought again" });
    const main = screen.getByRole("main");
    expect(main.textContent).not.toMatch(/\b(inflation|rate|index)\b/i);
    const amount = within(list).getByText("+$0.80");
    expect(amount.className).not.toMatch(/red|green|amber|blue/);
  });
});

describe("the wording of a total", () => {
  const total = (effect: string, percent: string | null) => ({
    effect,
    percent,
    cost_last_time: "100",
  });
  const stores = (whole: string, other: string): PriceChanges => ({
    ...full,
    total: total(whole, "1.00"),
    by_store: { ...full.by_store, other_store: { ...full.by_store.other_store, effect: other } },
  });

  it("says less, or the same, in words", () => {
    expect(totalSentence(total("-0.3500", "-2.92"))).toBe(
      "You paid $0.35 less than at last time's prices (-2.9%).",
    );
    expect(totalSentence(total("0.0040", "0.00"))).toBe(
      "You paid the same as at last time's prices.",
    );
    expect(totalSentence(total("1.0000", null))).toBe(
      "You paid $1.00 more than at last time's prices.",
    );
  });

  it("splits the total so that the two parts add up to it as shown", () => {
    // 10.60 and 10.60 would round to 11 and 11 beside a total of 21.
    expect(storeSentence(stores("21.2000", "10.6000"))).toBe(
      "$10 of that at the same store, $11 from buying somewhere else.",
    );
    expect(storeSentence(stores("21.0000", "-4.0000"))).toBe(
      "$25 more at the same store, $4 less from buying somewhere else.",
    );
    expect(storeSentence(stores("0.0000", "-4.0000"))).toBe(
      "$4.00 more at the same store, $4.00 less from buying somewhere else.",
    );
    expect(storeSentence({ ...full, by_store: noStores })).toBeNull();
  });

  it("signs an amount, and leaves out reasons that didn't happen", () => {
    expect([signedMoney("0.4"), signedMoney("-0.75"), signedMoney("0.001")]).toEqual([
      "+$0.40",
      "-$0.75",
      "$0.00",
    ]);
    expect(footnote({ ...full, counts: none, coverage: "0.5" })).toBe(
      "Covers 50% of grocery spending in this period.",
    );
    expect(footnote({ ...full, counts: none, coverage: null })).toBe("");
  });
});

describe("Price changes by quarter", () => {
  function mountTrend(route: RouteHandler) {
    mockApi({
      "GET /auth/me": () => jsonResponse(200, adminUser),
      "GET /inbox": () => jsonResponse(200, quietInbox),
      "GET /price-changes": () => jsonResponse(200, full),
      "GET /price-changes/items": () => jsonResponse(200, { items: [oats], next_cursor: null }),
      "GET /price-changes/trend": route,
    });
    return renderApp("/shop/price-changes");
  }

  it("draws a bar from 10 purchases, and only the count below that (Y25)", async () => {
    mountTrend(() => jsonResponse(200, trend));
    expect(await screen.findByRole("heading", { name: "By quarter" })).toBeInTheDocument();
    const bars = await screen.findAllByTestId("quarter");
    const parts = bars.map((b) =>
      [...b.querySelectorAll("[data-part]")].map((p) => p.getAttribute("data-part")),
    );
    expect(parts[1]).toEqual([]);
    expect(bars[1]).toHaveTextContent("9Q22025");
    // Always in the same order, and a part with none in it isn't drawn.
    expect(parts[2]).toEqual(["more", "same", "less"]);
    expect(parts[4]).toEqual(["same"]);
    expect(bars[2]).toHaveTextContent("40%30%30%10Q32025");
    // 1 of 40 is too thin a part to label.
    expect(bars[3]).toHaveTextContent("25%73%40Q42025");
    expect(bars.map((b) => b.textContent.includes("so far")).lastIndexOf(true)).toBe(7);
    expect(bars.filter((b) => b.textContent.includes("so far"))).toHaveLength(1);
    expect(screen.getByText(/A quarter with fewer than 10 has no bar\./)).toBeInTheDocument();
    for (const part of document.querySelectorAll("[data-part]")) {
      expect(part.className).not.toMatch(/red|green|amber|blue/);
    }
  });

  it("has the same numbers in a table (UI-10.4)", async () => {
    mountTrend(() => jsonResponse(200, trend));
    await userEvent.setup().click(await screen.findByText("Show the numbers"));
    const table = await screen.findByRole("table", { name: "Repeat purchases by quarter" });
    const rows = within(table)
      .getAllByRole("row")
      .slice(1)
      .map((r) => [...r.children].map((c) => c.textContent));
    expect(rows).toHaveLength(8);
    expect(rows[3]).toEqual(["October to December 2025", "10", "29", "1", "40"]);
    expect(rows[7]).toEqual(["October to December 2026, so far", "5", "5", "2", "12"]);
  });

  it("is left out while no quarter has enough", async () => {
    mountTrend(() => jsonResponse(200, { ...trend, quarters: trend.quarters.slice(0, 2) }));
    await screen.findByRole("list", { name: "Everything bought again" });
    await waitFor(() => expect(screen.queryByRole("heading", { name: "By quarter" })).toBeNull());
  });

  it("says when the quarters couldn't be loaded, and the page still works", async () => {
    mountTrend(() => jsonResponse(422, { error: { code: "bad", message: "No." } }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load the quarters");
    expect(screen.getByText(/120 bought again/)).toBeInTheDocument();
  });

  it("says when a refresh fails, also after quarters too thin to show", async () => {
    const thin = { ...trend, quarters: trend.quarters.slice(0, 2) };
    let failing = false;
    const { client } = mountTrend(() =>
      failing
        ? jsonResponse(422, { error: { code: "bad", message: "No." } })
        : jsonResponse(200, thin),
    );
    await screen.findByRole("list", { name: "Everything bought again" });
    await waitFor(() => expect(client.isFetching()).toBe(0));
    expect(screen.queryByRole("heading", { name: "By quarter" })).toBeNull();
    failing = true;
    void client.invalidateQueries({ queryKey: ["price-changes", "trend"] });
    expect(await screen.findByText(/Couldn't load the quarters/)).toBeInTheDocument();
  });

  it("shows older quarters when nothing was bought again in the last 12 months", async () => {
    mount({ ...full, counts: none, total: null, by_store: noStores, movers: [] });
    expect(
      await screen.findByText("Nothing bought again in the last 12 months."),
    ).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "By quarter" })).toBeInTheDocument();
  });
});
