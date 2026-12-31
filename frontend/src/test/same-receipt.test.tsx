import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { invalidatePurchases } from "../api/purchases";
import type { SameReceipt } from "../api/sameReceipt";
import { units } from "./catalog-fixtures";
import { chainLocation, marketLocation } from "./geo-fixtures";
import { adminUser, errorResponse, jsonResponse, mockApi, renderApp } from "./helpers";
import { receiptPurchase, receiptPurchaseId } from "./purchase-fixtures";

// A second photo of a receipt already read (04, 2H; issue 602).

const base = `/purchases/${receiptPurchaseId}`;
const other: SameReceipt = {
  id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f0602",
  purchased_at: receiptPurchase.purchased_at,
  status: "committed",
  source: "receipt",
};

function open(same: () => Response) {
  const calls = mockApi({
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok" }),
    "GET /units": () => jsonResponse(200, { items: units }),
    "GET /vendor-locations": () => jsonResponse(200, { items: [chainLocation, marketLocation] }),
    "GET /ingest-jobs": () => jsonResponse(200, { items: [] }),
    "GET /ingredients": () => jsonResponse(200, { items: [], next_cursor: null }),
    [`GET ${base}`]: () =>
      jsonResponse(200, {
        ...receiptPurchase,
        removal: { outcome: "delete", prices: 0, photo: true, blocked: null },
      }),
    [`GET ${base}/same-receipt`]: same,
    [`POST ${base}/not-the-same`]: () => jsonResponse(200, { items: [] }),
  });
  const { client } = renderApp(`/shop${base}`);
  return { calls, client };
}

describe("a receipt that may have been read already", () => {
  it("names the other purchase, leads to Remove, and leaves Commit alone", async () => {
    const scrolled = vi.fn();
    Element.prototype.scrollIntoView = scrolled;
    open(() => jsonResponse(200, { items: [other] }));
    const user = userEvent.setup();
    expect(await screen.findByText("This may be a receipt you already have.")).toBeVisible();
    const list = screen.getByRole("list", { name: "Purchases that match" });
    expect(within(list).getByRole("link")).toHaveAttribute("href", `/shop/purchases/${other.id}`);
    expect(list).toHaveTextContent("Committed");
    expect(screen.getByRole("button", { name: /^Commit/ })).toBeEnabled();
    await user.click(screen.getByRole("button", { name: "Remove this one…" }));
    expect(screen.getByRole("button", { name: "Remove purchase" })).toHaveFocus();
    expect(scrolled).toHaveBeenCalled();
    // It leads there again while the confirmation is open.
    await user.click(screen.getByRole("button", { name: "Remove purchase" }));
    await user.click(screen.getByRole("button", { name: "Remove this one…" }));
    expect(screen.getByRole("button", { name: "Keep it" })).toHaveFocus();
    expect(scrolled).toHaveBeenCalledTimes(2);
  });

  it("goes once a person says it isn't the same receipt", async () => {
    const { calls } = open(() => jsonResponse(200, { items: [other] }));
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: /^Not the same receipt as/ }));
    await waitFor(() =>
      expect(screen.queryByText("This may be a receipt you already have.")).toBeNull(),
    );
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ other_id: other.id });
  });

  it("asks again after a change to a purchase", async () => {
    let items = [other];
    const { client } = open(() => jsonResponse(200, { items }));
    expect(await screen.findByText("This may be a receipt you already have.")).toBeVisible();
    items = [];
    invalidatePurchases(client); // what every purchase mutation does
    await waitFor(() =>
      expect(screen.queryByText("This may be a receipt you already have.")).toBeNull(),
    );
  });

  it("says nothing when none matches", async () => {
    const { calls } = open(() => jsonResponse(200, { items: [] }));
    await screen.findByTestId("review");
    await waitFor(() => expect(calls.some((c) => c.path.endsWith("/same-receipt"))).toBe(true));
    expect(screen.queryByText(/a receipt you already have/)).toBeNull();
  });

  it("says so when it couldn't check", async () => {
    open(() => errorResponse(500, "internal", "No."));
    expect(
      await screen.findByText("Couldn't check whether this receipt was already read."),
    ).toBeInTheDocument();
  });
});
