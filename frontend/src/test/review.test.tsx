import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Purchase } from "../api/purchases";
import { flourProductId, hits, units } from "./catalog-fixtures";
import { chainLocation, chainLocationId, marketLocation, marketLocationId } from "./geo-fixtures";
import { adminUser, jsonResponse, mockApi, renderApp, type RecordedCall } from "./helpers";
import {
  discountLine,
  ingestJobId,
  receiptDocumentId,
  receiptPurchase,
  receiptPurchaseId,
  unmatchedLine,
} from "./purchase-fixtures";

const base = `/purchases/${receiptPurchaseId}`;

const NEXT_DRAFT = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f8f99";

function baseRoutes(purchase: () => Purchase) {
  return {
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok" }),
    "GET /units": () => jsonResponse(200, { items: units }),
    "GET /vendor-locations": () => jsonResponse(200, { items: [chainLocation, marketLocation] }),
    "GET /ingest-jobs": () => jsonResponse(200, { items: [] }),
    "GET /ingredients": () => jsonResponse(200, { items: [], next_cursor: null }),
    "GET /products/search": (call: RecordedCall) =>
      jsonResponse(200, { items: call.query.get("q")?.includes("flour") ? hits : [] }),
    [`GET ${base}`]: () => jsonResponse(200, purchase()),
  };
}

async function openReview() {
  await screen.findByTestId("review");
  return screen.getAllByTestId("review-line");
}

describe("receipt review", () => {
  it("labels a shortlist hit as a similar name and records that rung when accepted", async () => {
    // Issue 180: with no model answer, close catalog names are offered, never resolved.
    const similarLine = {
      ...unmatchedLine,
      suggestions: [
        {
          kind: "similar" as const,
          product_id: hits[1].id,
          ignore: false,
          label: "Riverbend Bread Flour",
          score: "0.520",
        },
      ],
    };
    const purchase = {
      ...receiptPurchase,
      lines: receiptPurchase.lines.map((l) => (l.id === unmatchedLine.id ? similarLine : l)),
    };
    const calls = mockApi({
      ...baseRoutes(() => purchase),
      [`POST ${base}/lines/${unmatchedLine.id}/resolve`]: () => jsonResponse(200, purchase),
    });
    const user = userEvent.setup();
    renderApp(base);
    const rows = await openReview();
    expect(rows[1]).toHaveAttribute("aria-selected", "true");
    expect(within(rows[1]).getByText("similar name")).toBeInTheDocument();
    expect(within(rows[1]).getByText("unidentified")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);

    rows[1].focus();
    await user.keyboard("{Enter}");
    const accept = await waitFor(() => {
      const found = calls.find(
        (c) => c.method === "POST" && c.path === `${base}/lines/${unmatchedLine.id}/resolve`,
      );
      expect(found).toBeDefined();
      return found;
    });
    expect(accept?.body).toEqual({ product_id: hits[1].id, accepted_kind: "similar" });
  });

  it("says when the date and total are stand-ins for what the reader could not find", async () => {
    // The upload time and the line sum fill the header fields and look like
    // answers; nothing on the screen said they were not read from the receipt.
    mockApi(
      baseRoutes(() => ({ ...receiptPurchase, flags: ["purchased_at_missing", "total_missing"] })),
    );
    renderApp(base);
    await openReview();
    expect(
      screen.getByText(
        /The date could not be read from the receipt, so Purchased at is when it was uploaded/,
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        /The total could not be read from the receipt, so Total is what the lines add up to/,
      ),
    ).toBeInTheDocument();
  });

  it("offers a lost decimal point back, one line or all of them, and applies nothing unasked", async () => {
    // #59: OCR read "3.49" as "349". The first misread line is the current one.
    const misread = (l: typeof unmatchedLine, total: string) => ({
      ...l,
      raw_text: `${l.raw_text} ${total}`,
      unit_price: null,
      line_total: `${total}.0000`,
      flags: ["decimal_missing", "exceeds_total"],
    });
    const first = misread(unmatchedLine, "349");
    const second = {
      ...misread(
        { ...unmatchedLine, id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f8299", seq: 5, suggestions: [] },
        "425",
      ),
    };
    const purchase = {
      ...receiptPurchase,
      flags: ["reconcile_mismatch", "decimals_restore_total"],
      lines: [...receiptPurchase.lines.filter((l) => l.id !== unmatchedLine.id), first, second],
    };
    const calls = mockApi({
      ...baseRoutes(() => purchase),
      [`PATCH ${base}/lines/${first.id}`]: () => jsonResponse(200, purchase),
      [`PATCH ${base}/lines/${second.id}`]: () => jsonResponse(200, purchase),
    });
    const user = userEvent.setup();
    renderApp(base);
    await openReview();
    expect(
      screen.getByText(
        /2 lines look like they lost their decimal points \(\$349\.00 for \$3\.49\)/,
      ),
    ).toBeInTheDocument();
    expect(calls.some((c) => c.method === "PATCH")).toBe(false);

    const current = screen
      .getAllByTestId("review-line")
      .find((r) => r.getAttribute("aria-selected") === "true")!;
    expect(within(current).getByText("decimal point missing?")).toBeInTheDocument();
    await user.click(within(current).getByRole("button", { name: "Use $3.49" }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === "PATCH" && c.path.endsWith(first.id))?.body).toEqual({
        line_total: "3.49",
      }),
    );

    await user.click(screen.getByRole("button", { name: "Restore 2 decimal points" }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === "PATCH" && c.path.endsWith(second.id))?.body).toEqual({
        line_total: "4.25",
      }),
    );
  });

  it("merges a line that is only a count into the item beside it, on a click", async () => {
    // #87: the reader could not tell which neighbour "5 @ 0.79" belongs to.
    const count = {
      ...unmatchedLine,
      id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f8305",
      seq: 5,
      raw_text: "5 @ 0.79",
      qty: "5",
      unit: "each",
      unit_price: "0.7900",
      line_total: "3.9500",
      suggestions: [],
      flags: ["quantity_line"],
    };
    const avocado = {
      ...unmatchedLine,
      id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f8306",
      seq: 6,
      raw_text: "AVOCADO 3.95 F",
      line_total: "3.9500",
      suggestions: [],
      flags: [],
    };
    const purchase = { ...receiptPurchase, lines: [...receiptPurchase.lines, count, avocado] };
    const calls = mockApi({
      ...baseRoutes(() => purchase),
      [`POST ${base}/lines/${count.id}/merge`]: () =>
        jsonResponse(200, { ...purchase, lines: receiptPurchase.lines }),
    });
    const user = userEvent.setup();
    renderApp(base);
    const rows = await openReview();
    const row = rows.find((r) => r.getAttribute("aria-label") === "Line 5: 5 @ 0.79")!;
    row.focus();
    expect(await within(row).findByText("only a quantity")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    // Line 4 above is an item too, but only the avocado comes to 5 at 0.79: that one is offered (2S).
    expect(within(row).getByText(/Fits line 6: 5 each × \$0\.79 = \$3\.95/)).toBeInTheDocument();
    expect(
      within(row).queryByRole("button", { name: /Merge line 5 into the line above/ }),
    ).not.toBeInTheDocument();
    await user.click(
      within(row).getByRole("button", { name: "Join line 5 to line 6, AVOCADO 3.95 F" }),
    );
    await waitFor(() =>
      expect(calls.find((c) => c.method === "POST" && c.path.endsWith("/merge"))?.body).toEqual({
        into_line_id: avocado.id,
      }),
    );
  });

  it("opens the product picker in a full-width row under its line", async () => {
    // #61: inside the Product cell the picker made the table wider than its
    // column, and the receipt text scrolled or squeezed out of view.
    mockApi(baseRoutes(() => receiptPurchase));
    const user = userEvent.setup();
    renderApp(base);
    const rows = await openReview();
    rows[1].focus();
    await user.keyboard("/");
    const box = await screen.findByRole("combobox", { name: "Product for line 2" });
    const pickRow = box.closest("tr")!;
    expect(pickRow).toHaveAttribute("data-testid", "review-pick-row");
    expect(pickRow.querySelector("td")).toHaveAttribute("colspan", "5");
    const current = screen
      .getAllByTestId("review-line")
      .find((r) => r.getAttribute("aria-selected") === "true")!;
    expect(pickRow.previousElementSibling).toBe(current);
    expect(within(current).getByText("Choosing below")).toBeInTheDocument();

    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByTestId("review-pick-row")).not.toBeInTheDocument());
  });

  it("widens the page for review, and only for review", async () => {
    // #61: at reading width the lines table scrolled sideways under the picker.
    mockApi(baseRoutes(() => receiptPurchase));
    const { unmount } = renderApp(base);
    await openReview();
    expect(document.getElementById("main")).toHaveAttribute("data-wide");
    expect(document.getElementById("main")).toHaveClass("max-w-7xl");
    unmount();

    mockApi(baseRoutes(() => ({ ...receiptPurchase, status: "committed" })));
    renderApp(base);
    await screen.findByRole("heading", { level: 1 });
    await waitFor(() => expect(screen.queryByTestId("review")).not.toBeInTheDocument());
    expect(document.getElementById("main")).not.toHaveAttribute("data-wide");
    expect(document.getElementById("main")).toHaveClass("max-w-4xl");
  });

  it("says when part of a long receipt could not be read", async () => {
    mockApi(baseRoutes(() => ({ ...receiptPurchase, flags: ["lines_partial"] })));
    renderApp(base);
    await openReview();
    expect(
      screen.getByText(/Part of this receipt could not be read, so some of its lines are missing/),
    ).toBeInTheDocument();
  });

  it("says quietly when the receipt was read from the text scan", async () => {
    mockApi(baseRoutes(() => ({ ...receiptPurchase, flags: ["ocr_fallback"] })));
    renderApp(base);
    await openReview();
    expect(
      screen.getByText("Read from the text scan: the image reader wasn't available."),
    ).toBeInTheDocument();
  });

  it("says quietly when the lines were read from the text scan", async () => {
    mockApi(baseRoutes(() => ({ ...receiptPurchase, flags: ["read_fallback"] })));
    renderApp(base);
    await openReview();
    expect(
      screen.getByText("Lines read from the text scan: the image reader found none."),
    ).toBeInTheDocument();
  });

  it("says nothing about the text scan when the image reader read it", async () => {
    mockApi(baseRoutes(() => ({ ...receiptPurchase, flags: [] })));
    renderApp(base);
    await openReview();
    expect(screen.queryByText(/Read from the text scan/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Lines read from the text scan/)).not.toBeInTheDocument();
  });

  it("says nothing about the date or total when both were read", async () => {
    mockApi(baseRoutes(() => ({ ...receiptPurchase, flags: [] })));
    renderApp(base);
    await openReview();
    expect(screen.queryByText(/could not be read from the receipt/)).not.toBeInTheDocument();
  });

  it("moves between lines with j/k and the arrows, accepts the top suggestion with Enter, and ignores with i", async () => {
    let purchase = receiptPurchase;
    const calls = mockApi({
      ...baseRoutes(() => purchase),
      [`POST ${base}/lines/${unmatchedLine.id}/resolve`]: () => {
        purchase = {
          ...purchase,
          lines: purchase.lines.map((l) =>
            l.id === unmatchedLine.id
              ? {
                  ...l,
                  product: {
                    id: hits[1].id,
                    name: hits[1].name,
                    brand: hits[1].brand,
                    pack_qty: hits[1].pack_qty,
                    pack_unit: hits[1].pack_unit,
                    category: hits[1].ingredient.category,
                    category_key: hits[1].ingredient.category_key,
                  },
                  resolution: "fuzzy",
                  resolved_by: adminUser.id,
                  suggestions: [],
                }
              : l,
          ),
        };
        return jsonResponse(200, purchase);
      },
      [`POST ${base}/lines/${receiptPurchase.lines[3].id}/resolve`]: () => {
        purchase = {
          ...purchase,
          lines: purchase.lines.map((l) =>
            l.seq === 4 ? { ...l, product: null, resolution: "ignored", flags: [] } : l,
          ),
        };
        return jsonResponse(200, purchase);
      },
    });
    const user = userEvent.setup();
    renderApp(base);
    const rows = await openReview();
    expect(rows).toHaveLength(4);

    // The confirmed-alias line is quiet; the first line needing attention is current.
    expect(rows[0]).toHaveAttribute("data-quiet", "true");
    expect(rows[1]).toHaveAttribute("aria-selected", "true");
    expect(rows[1]).toHaveAttribute("tabindex", "0");
    expect(rows[0]).toHaveAttribute("tabindex", "-1");
    // Flags and suggestions draw the eye; the outlier is not quiet.
    expect(rows[3]).not.toHaveAttribute("data-quiet");
    expect(within(rows[3]).getByText("price outlier")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "The lines are off by $0.50" })).toBeInTheDocument();
    // A screen's width, not the multi-megabyte original, which the link opens.
    expect(screen.getByRole("img", { name: "The receipt as photographed" })).toHaveAttribute(
      "src",
      `/api/v1/receipts/${receiptDocumentId}/image?width=1024`,
    );
    expect(
      screen.getByRole("link", { name: "Open the receipt photo at full size" }),
    ).toHaveAttribute("href", `/api/v1/receipts/${receiptDocumentId}/image`);
    expect(screen.getByLabelText("Keyboard shortcuts")).toHaveTextContent(
      "accept the top suggestion",
    );

    rows[1].focus();
    await user.keyboard("j");
    expect(screen.getAllByTestId("review-line")[2]).toHaveFocus();
    await user.keyboard("k");
    expect(screen.getAllByTestId("review-line")[1]).toHaveFocus();
    await user.keyboard("{ArrowUp}");
    expect(screen.getAllByTestId("review-line")[0]).toHaveFocus();
    await user.keyboard("{ArrowDown}");
    expect(screen.getAllByTestId("review-line")[1]).toHaveFocus();

    // Enter accepts the top suggestion and says which rung it came from.
    await user.keyboard("{Enter}");
    const accept = await waitFor(() => {
      const found = calls.find(
        (c) => c.method === "POST" && c.path === `${base}/lines/${unmatchedLine.id}/resolve`,
      );
      expect(found).toBeDefined();
      return found;
    });
    expect(accept?.body).toEqual({ product_id: hits[1].id, accepted_kind: "fuzzy" });
    const second = await waitFor(() => {
      const row = screen.getAllByTestId("review-line")[1];
      expect(within(row).getByRole("link", { name: "Riverbend Bread Flour" })).toBeInTheDocument();
      return row;
    });
    expect(within(second).getByText("fuzzy alias")).toBeInTheDocument();

    // i marks the current line ignored, with no accepted_kind.
    screen.getAllByTestId("review-line")[3].focus();
    await user.keyboard("i");
    const ignore = await waitFor(() => {
      const found = calls.find(
        (c) =>
          c.method === "POST" && c.path === `${base}/lines/${receiptPurchase.lines[3].id}/resolve`,
      );
      expect(found).toBeDefined();
      return found;
    });
    expect(ignore?.body).toEqual({ ignore: true });
    await waitFor(() =>
      expect(
        within(screen.getAllByTestId("review-line")[3]).getByText("ignored", {
          selector: "span.italic",
        }),
      ).toBeInTheDocument(),
    );
  });

  it("opens the product typeahead with / and resolves the line with the chosen product", async () => {
    let purchase = receiptPurchase;
    const calls = mockApi({
      ...baseRoutes(() => purchase),
      [`POST ${base}/lines/${unmatchedLine.id}/resolve`]: () => {
        purchase = {
          ...purchase,
          lines: purchase.lines.map((l) =>
            l.id === unmatchedLine.id
              ? {
                  ...l,
                  product: {
                    id: flourProductId,
                    name: "All-Purpose Flour",
                    brand: "Millstone",
                    pack_qty: "5",
                    pack_unit: "lb",
                    category: "pantry",
                    category_key: "pantry",
                  },
                  resolution: "manual",
                  resolved_by: adminUser.id,
                  suggestions: [],
                }
              : l,
          ),
        };
        return jsonResponse(200, purchase);
      },
    });
    const user = userEvent.setup();
    renderApp(base);
    const rows = await openReview();

    rows[1].focus();
    await user.keyboard("/");
    const box = await screen.findByRole("combobox", { name: "Product for line 2" });
    await waitFor(() => expect(box).toHaveFocus());
    await user.keyboard("flour");
    // Scoped to the typeahead: the discount line's "Attach to" select also has an option naming this product.
    await user.click(
      await within(screen.getByRole("listbox", { name: "Products" })).findByRole("option", {
        name: /All-Purpose Flour/,
      }),
    );

    const post = await waitFor(() => {
      const found = calls.find(
        (c) => c.method === "POST" && c.path === `${base}/lines/${unmatchedLine.id}/resolve`,
      );
      expect(found).toBeDefined();
      return found;
    });
    expect(post?.body).toEqual({ product_id: flourProductId });
    await waitFor(() =>
      expect(
        screen.queryByRole("combobox", { name: "Product for line 2" }),
      ).not.toBeInTheDocument(),
    );
    expect(
      within(screen.getAllByTestId("review-line")[1]).getByRole("link", {
        name: "Millstone All-Purpose Flour",
      }),
    ).toBeInTheDocument();
  });

  it("reattaches a discount to another item with a PATCH of parent_line_id, and detaches with clear_parent", async () => {
    let purchase = receiptPurchase;
    const calls = mockApi({
      ...baseRoutes(() => purchase),
      [`PATCH ${base}/lines/${discountLine.id}`]: (call) => {
        const body = call.body as { parent_line_id?: string; clear_parent?: boolean };
        purchase = {
          ...purchase,
          lines: purchase.lines.map((l) =>
            l.id === discountLine.id
              ? { ...l, parent_line_id: body.clear_parent ? null : (body.parent_line_id ?? null) }
              : l,
          ),
        };
        return jsonResponse(200, purchase);
      },
    });
    const user = userEvent.setup();
    renderApp(base);
    await openReview();

    // Only the line being worked on shows its controls (#35): open line 3.
    expect(screen.queryByRole("combobox", { name: "Attach line 3 to" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Open line 3" }));
    const attach = screen.getByRole("combobox", { name: "Attach line 3 to" });
    expect(attach).toHaveValue("");
    await user.selectOptions(attach, unmatchedLine.id);
    await waitFor(() => expect(calls.filter((c) => c.method === "PATCH")).toHaveLength(1));
    expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({
      parent_line_id: unmatchedLine.id,
    });
    await waitFor(() =>
      expect(screen.getByRole("combobox", { name: "Attach line 3 to" })).toHaveValue(
        unmatchedLine.id,
      ),
    );

    await user.selectOptions(screen.getByRole("combobox", { name: "Attach line 3 to" }), "");
    await waitFor(() => expect(calls.filter((c) => c.method === "PATCH")).toHaveLength(2));
    expect(calls.filter((c) => c.method === "PATCH")[1].body).toEqual({ clear_parent: true });
  });

  it("commits with c then Enter, shows the committed purchase with Reopen, and reopens into review", async () => {
    let purchase = receiptPurchase;
    const calls = mockApi({
      ...baseRoutes(() => purchase),
      [`POST ${base}/commit`]: () => {
        purchase = {
          ...purchase,
          status: "committed",
          lines: purchase.lines.map((l) =>
            l.seq === 1 || l.seq === 4 ? { ...l, observation_id: `obs-${l.seq}` } : l,
          ),
        };
        return jsonResponse(200, purchase);
      },
      [`POST ${base}/reopen`]: () => {
        purchase = { ...purchase, status: "reviewed" };
        return jsonResponse(200, purchase);
      },
      // Another draft waits, so the commit notice offers it (G9).
      "GET /purchases": () =>
        jsonResponse(200, { items: [{ ...receiptPurchase, id: NEXT_DRAFT }], next_cursor: null }),
    });
    const user = userEvent.setup();
    renderApp(base);
    const rows = await openReview();

    rows[1].focus();
    await user.keyboard("c");
    const dialog = await screen.findByRole("dialog", { name: "Commit this purchase?" });
    expect(dialog).toHaveTextContent(
      "2 prices will be added to your price book. 1 line has no product and waits in To identify.",
    );
    expect(within(dialog).getByRole("button", { name: "Commit anyway" })).toHaveFocus();
    await user.keyboard("{Enter}");

    await waitFor(() =>
      expect(calls.some((c) => c.method === "POST" && c.path === `${base}/commit`)).toBe(true),
    );
    expect(await screen.findByRole("button", { name: "Reopen" })).toBeInTheDocument();
    expect(screen.queryByTestId("review")).not.toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Lines" });
    const lines = within(table).getAllByRole("row").slice(1);
    expect(lines[0]).toHaveTextContent("observed");
    expect(lines[1]).toHaveTextContent("unresolved");
    expect(lines[1]).toHaveTextContent("no observation");
    expect(screen.getByRole("link", { name: "to-identify queue" })).toHaveAttribute(
      "href",
      "/shop/receipts/identify",
    );
    // A receipt purchase has no entry-form Edit; the review screen is its editor.
    expect(screen.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
    // The page stays, with what the commit did and the way to the next draft (G9).
    const notice = await screen.findByTestId("notice");
    expect(notice).toHaveTextContent("Committed. 2 prices added to the price book.");
    expect(within(notice).getByRole("link", { name: "Next draft" })).toHaveAttribute(
      "href",
      `/shop/purchases/${NEXT_DRAFT}`,
    );
    const draftQuery = calls.find((c) => c.method === "GET" && c.path.startsWith("/purchases?"));
    expect(draftQuery?.query.get("status")).toBe("draft");

    await user.click(screen.getByRole("button", { name: "Reopen" }));
    await waitFor(() =>
      expect(calls.some((c) => c.method === "POST" && c.path === `${base}/reopen`)).toBe(true),
    );
    expect(await screen.findByTestId("review")).toBeInTheDocument();
    // A confirmation about the commit does not outlive the reopen.
    expect(screen.queryByTestId("notice")).not.toBeInTheDocument();
  });

  it("Escape closes the commit dialog without committing", async () => {
    const calls = mockApi(baseRoutes(() => receiptPurchase));
    const user = userEvent.setup();
    renderApp(base);
    const rows = await openReview();
    rows[1].focus();
    await user.keyboard("c");
    const dialog = await screen.findByRole("dialog", { name: "Commit this purchase?" });
    // The shared Dialog keeps Tab inside (issue 314): Commit, Cancel, the way to the problem, then Commit again.
    const commitButton = within(dialog).getByRole("button", { name: "Commit anyway" });
    expect(commitButton).toHaveFocus();
    await user.tab();
    expect(within(dialog).getByRole("button", { name: "Cancel" })).toHaveFocus();
    await user.tab();
    expect(within(dialog).getByRole("button", { name: "Show why it's off" })).toHaveFocus();
    await user.tab();
    expect(commitButton).toHaveFocus();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  it("offers the ingest job's ranked location candidates and saves the chosen one in the header", async () => {
    let purchase: Purchase = { ...receiptPurchase, vendor_location: null };
    const calls = mockApi({
      ...baseRoutes(() => purchase),
      // A branch with a saved address shows it on its chip (#86).
      "GET /vendor-locations": () =>
        jsonResponse(200, {
          // pii-scan: allow invented street
          items: [{ ...chainLocation, address: "4 Pier Lane" }, marketLocation],
        }),
      "GET /ingest-jobs": () =>
        jsonResponse(200, {
          items: [
            {
              id: ingestJobId,
              receipt_document_id: receiptDocumentId,
              stage: "review",
              status: "needs_review",
              attempts: 1,
              last_error: null,
              purchase_id: receiptPurchaseId,
              created_at: "2026-09-20T18:05:30Z",
              updated_at: "2026-09-20T18:06:00Z",
            },
          ],
        }),
      [`GET /ingest-jobs/${ingestJobId}`]: () =>
        jsonResponse(200, {
          id: ingestJobId,
          stage: "review",
          status: "needs_review",
          purchase_id: receiptPurchaseId,
          last_error: null,
          stage_results: [
            {
              id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9201",
              stage: "header",
              adapter: "llm",
              adapter_version: "1",
              duration_ms: 12,
              created_at: "2026-09-20T18:05:40Z",
              output: {
                parsed: true,
                location: {
                  matched: false,
                  vendor_location_id: null,
                  vendor_id: null,
                  candidates: [
                    {
                      vendor_location_id: marketLocationId,
                      vendor_id: marketLocation.vendor.id,
                      vendor_name: marketLocation.vendor.name,
                      location_name: marketLocation.name,
                      score: "1.200",
                      evidence: {},
                    },
                    {
                      vendor_location_id: chainLocationId,
                      vendor_id: chainLocation.vendor.id,
                      vendor_name: chainLocation.vendor.name,
                      location_name: chainLocation.name,
                      score: "0.900",
                      evidence: {},
                    },
                  ],
                },
              },
            },
          ],
        }),
      [`PATCH ${base}`]: (call) => {
        const body = call.body as { vendor_location_id: string };
        purchase = {
          ...purchase,
          vendor_location: {
            id: body.vendor_location_id,
            name: chainLocation.name,
            vendor: { id: chainLocation.vendor.id, name: chainLocation.vendor.name, kind: "chain" },
          },
        };
        return jsonResponse(200, purchase);
      },
    });
    const user = userEvent.setup();
    renderApp(base);
    await openReview();

    const candidates = await screen.findByRole("list", { name: "Location candidates" });
    const buttons = within(candidates).getAllByRole("button");
    // Ranked, but the raw match score is not shown: it means nothing to a person.
    expect(buttons.map((b) => b.textContent)).toEqual([
      "Pier Farmers Market",
      // pii-scan: allow invented street
      "Millstone Market — Millstone Harbour4 Pier Lane",
    ]);
    expect(screen.getByLabelText("Location")).toHaveValue("");

    await user.click(buttons[1]);
    expect(screen.getByLabelText("Location")).toHaveValue(chainLocationId);
    await user.click(screen.getByRole("button", { name: "Save header" }));
    await waitFor(() =>
      expect(calls.some((c) => c.method === "PATCH" && c.path === base)).toBe(true),
    );
    expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({
      vendor_location_id: chainLocationId,
    });
    expect(await screen.findByRole("heading", { name: /Millstone Market/ })).toBeInTheDocument();
    // Found by /devex-review: the save gave no sign it had worked.
    expect(await screen.findByText("Saved.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save header" }));
    expect(await screen.findByText("Nothing has changed.")).toBeInTheDocument();
  });
});

describe("the commit notice (review follow-ups)", () => {
  it("says so at once, and a reopen before the draft lookup answers keeps it away", async () => {
    let purchase = receiptPurchase;
    let answerDrafts: (r: Response) => void = () => {};
    mockApi({
      ...baseRoutes(() => purchase),
      [`POST ${base}/commit`]: () => {
        purchase = {
          ...purchase,
          status: "committed",
          lines: purchase.lines.map((l) => (l.seq === 1 ? { ...l, observation_id: "obs-1" } : l)),
        };
        return jsonResponse(200, purchase);
      },
      [`POST ${base}/reopen`]: () => {
        purchase = { ...purchase, status: "reviewed" };
        return jsonResponse(200, purchase);
      },
      "GET /purchases": () => new Promise<Response>((r) => (answerDrafts = r)),
    });
    const user = userEvent.setup();
    renderApp(base);
    const rows = await openReview();
    rows[1].focus();
    await user.keyboard("c");
    await user.keyboard("{Enter}");

    // Shown before the draft lookup answers.
    expect(await screen.findByTestId("notice")).toHaveTextContent(
      "Committed. 1 price added to the price book.",
    );
    await user.click(await screen.findByRole("button", { name: "Reopen" }));
    await screen.findByTestId("review");
    expect(screen.queryByTestId("notice")).not.toBeInTheDocument();

    answerDrafts(
      jsonResponse(200, { items: [{ ...receiptPurchase, id: NEXT_DRAFT }], next_cursor: null }),
    );
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByTestId("notice")).not.toBeInTheDocument();
  });

  it("says where the lines went when a commit adds no prices because none is identified", async () => {
    // Found dogfooding a first receipt: every line unidentified, and the notice
    // said its prices were "already in the price book".
    const unidentified = receiptPurchase.lines.map((l) => ({
      ...l,
      product: null,
      resolution: "unmatched",
      observation_id: null,
      suggestions: [],
    }));
    let purchase: Purchase = { ...receiptPurchase, lines: unidentified };
    mockApi({
      ...baseRoutes(() => purchase),
      [`POST ${base}/commit`]: () => {
        purchase = { ...purchase, status: "committed" };
        return jsonResponse(200, purchase);
      },
      "GET /purchases": () => jsonResponse(200, { items: [], next_cursor: null }),
    });
    const user = userEvent.setup();
    renderApp(base);
    const rows = await openReview();
    rows[0].focus();
    await user.keyboard("c");
    await user.keyboard("{Enter}");
    const notice = await screen.findByTestId("notice");
    const items = unidentified.filter((l) => l.line_kind === "item").length;
    expect(notice).toHaveTextContent(
      `Committed. No prices yet: ${items} lines wait in To identify`,
    );
    expect(within(notice).getByRole("link", { name: "Name them" })).toHaveAttribute(
      "href",
      "/shop/receipts/identify?mode=name",
    );
  });

  it("does not count prices a recommit kept as added", async () => {
    // Reopened with its observations live; committing again without changes adds none.
    let purchase: Purchase = {
      ...receiptPurchase,
      status: "reviewed",
      lines: receiptPurchase.lines.map((l) =>
        l.seq === 1 ? { ...l, observation_id: "obs-1" } : l,
      ),
    };
    mockApi({
      ...baseRoutes(() => purchase),
      [`POST ${base}/commit`]: () => {
        purchase = { ...purchase, status: "committed" };
        return jsonResponse(200, purchase);
      },
      "GET /purchases": () => jsonResponse(200, { items: [], next_cursor: null }),
    });
    const user = userEvent.setup();
    renderApp(base);
    const rows = await openReview();
    rows[1].focus();
    await user.keyboard("c");
    await user.keyboard("{Enter}");
    expect(await screen.findByTestId("notice")).toHaveTextContent(
      "Committed. Its prices were already in the price book.",
    );
    expect(
      within(screen.getByTestId("notice")).queryByRole("link", { name: "Next draft" }),
    ).not.toBeInTheDocument();
  });

  it("says which waiting lines the commit also matched (issue 589)", async () => {
    let purchase: Purchase = receiptPurchase;
    mockApi({
      ...baseRoutes(() => purchase),
      [`POST ${base}/commit`]: () => {
        purchase = { ...purchase, status: "committed" };
        return jsonResponse(200, { ...purchase, also_matched: 2 });
      },
      "GET /purchases": () => jsonResponse(200, { items: [], next_cursor: null }),
    });
    const user = userEvent.setup();
    renderApp(base);
    const rows = await openReview();
    rows[1].focus();
    await user.keyboard("c");
    await user.keyboard("{Enter}");
    expect(await screen.findByTestId("notice")).toHaveTextContent("Also matched 2 waiting lines.");
  });
});
