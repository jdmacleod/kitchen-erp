// Rows the scan prints like purchases that no line accounts for are named in
// review, so a person can add the missing line without hunting the image.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Purchase } from "../api/purchases";
import { PANEL } from "../lib/commitProblem";
import { rowAmount } from "../lib/unreadRows";
import { units } from "./catalog-fixtures";
import { chainLocation, marketLocation } from "./geo-fixtures";
import { adminUser, jsonResponse, mockApi, renderApp } from "./helpers";
import { aliasLine, receiptPurchase, receiptPurchaseId } from "./purchase-fixtures";

const base = `/purchases/${receiptPurchaseId}`;

function render(purchase: Purchase) {
  const calls = mockApi({
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok" }),
    "GET /units": () => jsonResponse(200, { items: units }),
    "GET /vendor-locations": () => jsonResponse(200, { items: [chainLocation, marketLocation] }),
    "GET /ingest-jobs": () => jsonResponse(200, { items: [] }),
    "GET /ingredients": () => jsonResponse(200, { items: [], next_cursor: null }),
    [`GET ${base}`]: () => jsonResponse(200, purchase),
    [`POST ${base}/lines`]: () => jsonResponse(201, purchase),
    [`POST ${base}/commit`]: () => jsonResponse(200, { ...purchase, status: "committed" }),
    [`POST ${base}/unread-rows`]: () => jsonResponse(200, purchase),
  });
  renderApp(base);
  return calls;
}

const flagged: Purchase = {
  ...receiptPurchase,
  status: "draft",
  flags: [...receiptPurchase.flags, "rows_not_read"],
};

/** Rows that all need nothing are one line, which opens. */
async function openRows(summary: string) {
  await screen.findByTestId("review");
  await userEvent.click(screen.getByText(summary));
}

const SAVING = "1 printed row not added: a saving already in the price.";

describe("rows not read", () => {
  it("names each row the reading kept", async () => {
    render({
      ...flagged,
      printed_checks: { unread_rows: ["FERNLEAF BASIL 0.89 F", "MOSSGLEN OATS 3.10 F"] },
    });
    await screen.findByTestId("review");
    expect(
      screen.getByText(/These rows on the receipt print an amount but were not read as lines/),
    ).toBeInTheDocument();
    expect(screen.getByText("FERNLEAF BASIL 0.89 F")).toBeInTheDocument();
    expect(screen.getByText("MOSSGLEN OATS 3.10 F")).toBeInTheDocument();
  });

  it("offers a lost copy of a row that was read once", async () => {
    const read = receiptPurchase.lines[0].raw_text ?? "";
    render({
      ...flagged,
      printed_checks: { unread_rows: [`${read} 0.89 F`], repeats_read: { [`${read} 0.89 F`]: 1 } },
      lines: receiptPurchase.lines.map((line, i) =>
        i === 0 ? { ...line, raw_text: `${read} 0.89 F` } : line,
      ),
    });
    await screen.findByTestId("review");
    expect(screen.getByRole("button", { name: "Add as a purchase $0.89" })).toBeInTheDocument();
  });

  it("says one row in the singular", async () => {
    render({ ...flagged, printed_checks: { unread_rows: ["FERNLEAF BASIL 0.89 F"] } });
    await screen.findByTestId("review");
    expect(
      screen.getByText(/This row on the receipt prints an amount but was not read as a line/),
    ).toBeInTheDocument();
  });

  it("keeps the general sentence for a reading that kept no rows", async () => {
    render({ ...flagged, printed_checks: null });
    await screen.findByTestId("review");
    expect(
      screen.getByText(/Some rows on the receipt print an amount but were not read as lines/),
    ).toBeInTheDocument();
  });

  it("adds a row as an item at the amount it prints, in one click", async () => {
    const calls = render({
      ...flagged,
      printed_checks: { unread_rows: ["FERNLEAF BASIL $0.89 F", "MOSSGLEN OATS 3.10 F"] },
    });
    const user = userEvent.setup();
    await screen.findByTestId("review");
    await user.click(screen.getByRole("button", { name: "Add as a purchase $0.89" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      raw_text: "FERNLEAF BASIL $0.89 F",
      line_kind: "item",
      line_total: "0.89",
    });
  });

  it("says a row already added is added", async () => {
    const line = { ...receiptPurchase.lines[0], raw_text: "FERNLEAF BASIL 0.89 F" };
    render({
      ...flagged,
      lines: [...receiptPurchase.lines, { ...line, id: "added-line", seq: 99 }],
      printed_checks: { unread_rows: ["FERNLEAF BASIL 0.89 F"] },
    });
    await openRows("Every printed row is accounted for.");
    expect(screen.getByText("Added")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Add as a purchase/ })).not.toBeInTheDocument();
  });

  it("reads the last amount a row prints, and no amount from a saving", () => {
    expect(rowAmount("MOSSGLEN OATS 2 @ 1.55 3.10 F")).toBe("3.10");
    expect(rowAmount("KESTREL JAM 4,25")).toBe("4.25");
    expect(rowAmount("MEMBER SAVINGS 1.00-")).toBeNull();
    expect(rowAmount("FERNLEAF BASIL")).toBeNull();
    expect(rowAmount("RETURNED PLUMS -2.50")).toBeNull();
    expect(rowAmount("HARBOR GRILL 1,234.56")).toBe("1234.56");
  });

  it("offers a row printed twice again when only one was added", async () => {
    const line = { ...receiptPurchase.lines[0], raw_text: "FERNLEAF BASIL 0.89 F" };
    render({
      ...flagged,
      lines: [...receiptPurchase.lines, { ...line, id: "added-line", seq: 99 }],
      printed_checks: { unread_rows: ["FERNLEAF BASIL 0.89 F", "FERNLEAF BASIL 0.89 F"] },
    });
    await screen.findByTestId("review");
    expect(screen.getAllByText("Added")).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Add as a purchase $0.89" })).toBeInTheDocument();
  });

  it("says what each choice does, and records a row as not needed", async () => {
    const row = "FERNLEAF BASIL 0.89 F";
    const calls = render({ ...flagged, printed_checks: { unread_rows: [row] } });
    const user = userEvent.setup();
    await screen.findByTestId("review");
    expect(
      screen.getByText("As a purchase, the lines come to $12.39, $0.39 over the total."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("As a saving already in the price, the lines don't change."),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Not needed" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ row, not_needed: true });
  });

  it("offers to take back a row said not to be needed", async () => {
    const row = "FERNLEAF BASIL 0.89 F";
    render({ ...flagged, printed_checks: { unread_rows: [row], rows_not_needed: [row] } });
    await openRows("Every printed row is accounted for.");
    expect(screen.getByText("Not needed")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Undo" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Add as/ })).not.toBeInTheDocument();
  });
});

describe("committing a receipt that is not finished", () => {
  it("names the problem and leads to the panel that deals with it", async () => {
    render({ ...flagged, printed_checks: { unread_rows: ["FERNLEAF BASIL 0.89 F"] } });
    await screen.findByTestId("review");
    await userEvent.click(screen.getByRole("button", { name: "Commit purchase" }));
    const dialog = await screen.findByRole("dialog", { name: "Commit this purchase?" });
    expect(dialog).toHaveTextContent(
      "The lines are $0.50 short of the receipt's total. 1 printed row was not read as a line.",
    );
    expect(dialog).not.toHaveTextContent(/missing/);
    await userEvent.click(within(dialog).getByRole("button", { name: "Show what was not read" }));
    await waitFor(() => expect(document.getElementById(PANEL.rows)).toHaveFocus());
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});

describe("a receipt whose lines match its total", () => {
  // Savings of 1.35 are missing from the lines, and the row not read prints 1.35.
  const finished: Purchase = {
    ...flagged,
    flags: ["rows_not_read"],
    tax: null,
    total: "9.98",
    computed_total: "9.98",
    lines: [
      { ...aliasLine, qty: "2", line_total: "9.98", flags: ["qty_from_line_above"] },
      {
        ...aliasLine,
        id: "saving",
        seq: 2,
        raw_text: "CLUB SAVINGS 0.60",
        line_kind: "discount",
        product: null,
        parent_line_id: aliasLine.id,
        line_total: "0",
        in_price_amount: "0.60",
        flags: ["saving_in_price_by_habit"],
      },
    ],
    printed_checks: { unread_rows: ["ECPN MILLSTONE 1.35"], savings_total: "1.95", item_count: 2 },
  };

  it("is ready to commit, and says the row is a saving with nothing to add", async () => {
    render(finished);
    await screen.findByTestId("review");
    expect(screen.getByText(/The lines match the receipt's total of \$9.98/)).toHaveTextContent(
      "Ready to commit.",
    );
    // The bar beside Commit says the same as the top of the page.
    expect(
      screen.getByText("Ready to commit. 1 price will be added to your price book."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Nothing to add/)).not.toBeInTheDocument();
    await openRows(SAVING);
    expect(
      screen.getByText("This looks like a $1.35 saving already in the price. Nothing to add."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/some lines are missing/)).not.toBeInTheDocument();
    expect(screen.getByText("Needs you 0")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Add as/ })).not.toBeInTheDocument();
  });

  it("still lets a person add the row, as a saving that changes nothing", async () => {
    const calls = render(finished);
    const user = userEvent.setup();
    await openRows(SAVING);
    await user.click(screen.getByRole("button", { name: "Add it anyway" }));
    await user.click(screen.getByRole("button", { name: "Add as a saving in the price $1.35" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      raw_text: "ECPN MILLSTONE 1.35",
      line_kind: "discount",
      line_total: "1.35",
      in_price: true,
    });
  });

  it("is ready though part of the reading failed, since nothing is missing", async () => {
    render({ ...finished, flags: ["lines_partial", "rows_not_read"] });
    await screen.findByTestId("review");
    expect(screen.getAllByText(/Ready to commit/)).toHaveLength(2);
    expect(screen.queryByText(/lines are missing/)).not.toBeInTheDocument();
  });

  it("commits in one click, and the tags the total settled ask nothing", async () => {
    const calls = render(finished);
    await screen.findByTestId("review");
    expect(screen.getByText("in the price, as at this store before")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Commit purchase" }));
    await waitFor(() => expect(calls.some((c) => c.path === `${base}/commit`)).toBe(true));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("asks when the key is used, since a key is easily hit by mistake", async () => {
    const calls = render(finished);
    await screen.findByTestId("review");
    screen.getAllByTestId("review-line")[0].focus();
    await userEvent.keyboard("c");
    const dialog = await screen.findByRole("dialog", { name: "Commit this purchase?" });
    expect(within(dialog).getByRole("button", { name: "Commit" })).toHaveFocus();
    expect(calls.some((c) => c.path === `${base}/commit`)).toBe(false);
  });

  it("is not ready while an item has no product", async () => {
    render({
      ...finished,
      lines: [{ ...finished.lines[0], product: null, resolution: "unmatched" }, finished.lines[1]],
    });
    await screen.findByTestId("review");
    expect(screen.queryByText(/Ready to commit/)).not.toBeInTheDocument();
  });
});
