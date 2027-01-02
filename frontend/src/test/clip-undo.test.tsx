// Undo for receipt lines matched by a clipped page (issue 684). Everything here is invented.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { identifiedNote } from "../components/catalog/ProposalStatusNotice";
import { flourProduct, flourProductId, units } from "./catalog-fixtures";
import { adminUser, errorResponse, jsonResponse, mockApi, renderApp } from "./helpers";

const id = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9c02";
const UNDO = `POST /product-proposals/${id}/undo-match`;
const lines = {
  vendor_id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9c10",
  vendor_name: "Juniper Market",
  raw_text_norm: "PICKLED BEETS",
  waiting: 2,
  shares_word: true,
};
const match = {
  proposal_id: id,
  vendor_name: lines.vendor_name,
  raw_text_norm: lines.raw_text_norm,
  lines: 2,
};
const waiting = {
  id,
  kind: "product_update",
  status: "pending",
  product_id: flourProductId,
  capture: null,
  fields: { title: { value: "Aged Gouda", source: "page_data", alternatives: [] } },
  match: {
    strong: { product_id: flourProductId, reason: "listing" },
    candidates: [],
    preselect: `update:${flourProductId}`,
  },
  listing: null,
  price: null,
  photos: [],
  jobs: [],
  decided_at: null,
  result: null,
  created_at: "2026-12-30T10:00:00Z",
  for_lines: lines,
};

function routes(state: { undone: boolean }, undo?: () => Response) {
  const empty = () => jsonResponse(200, { items: [], next_cursor: null });
  return {
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok" }),
    "GET /units": () => jsonResponse(200, { items: units }),
    "GET /inbox": () => jsonResponse(200, { items: [], reading: { count: 0, oldest_at: null } }),
    "GET /product-proposals": () => jsonResponse(200, { items: [], counts: {} }),
    [`GET /product-proposals/${id}`]: () => jsonResponse(200, waiting),
    [`POST /product-proposals/${id}/accept`]: () =>
      jsonResponse(200, {
        ...waiting,
        status: "accepted",
        result: { product_id: flourProductId, identified_lines: 2 },
      }),
    "GET /price-observations": empty,
    [`GET /products/${flourProductId}`]: () => jsonResponse(200, flourProduct),
    [`GET /products/${flourProductId}/photos`]: () =>
      jsonResponse(200, { items: [], primary_image_id: null }),
    [`GET /products/${flourProductId}/prices`]: () => jsonResponse(200, { points: [], latest: [] }),
    [`GET /products/${flourProductId}/clip-matches`]: () =>
      jsonResponse(200, { items: state.undone ? [] : [match] }),
    [UNDO]:
      undo ??
      (() => {
        state.undone = true;
        return jsonResponse(200, { lines: 2 });
      }),
  };
}

describe("undoing a clip's match", () => {
  it("is offered on the notice after accepting", async () => {
    const calls = mockApi(routes({ undone: false }));
    const user = userEvent.setup();
    renderApp(`/catalog/products/review/${id}`);
    await user.click(await screen.findByRole("button", { name: "Accept" }));
    const notice = await screen.findByTestId("notice");
    expect(notice).toHaveTextContent(
      `Updated ${flourProduct.name}. Matched 2 lines reading PICKLED BEETS to ${flourProduct.name}.`,
    );
    await user.click(within(notice).getByRole("button", { name: "Undo the match" }));
    await waitFor(() =>
      expect(screen.getByTestId("notice")).toHaveTextContent(
        "Undone. 2 lines are back in To identify.",
      ),
    );
    expect(screen.queryByRole("button", { name: "Undo the match" })).toBeNull();
    expect(calls.filter((c) => c.path.endsWith("/undo-match"))).toHaveLength(1);
  });

  it("stays on the product's page until it is undone", async () => {
    mockApi(routes({ undone: false }));
    const user = userEvent.setup();
    renderApp(`/catalog/products/${flourProductId}`);
    expect(await screen.findByText("Matched from a clipped page")).toBeInTheDocument();
    expect(screen.getByText(/at Juniper Market \(2 lines\)/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Undo matching PICKLED BEETS" }));
    expect(await screen.findByText("Undone. 2 lines are back in To identify.")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText("Matched from a clipped page")).toBeNull());
  });

  it("says why when it can't be undone", async () => {
    const message = "No receipt line still has that match.";
    mockApi(
      routes({ undone: false }, () =>
        jsonResponse(409, { error: { code: "nothing_to_undo", message } }),
      ),
    );
    const user = userEvent.setup();
    renderApp(`/catalog/products/${flourProductId}`);
    await user.click(await screen.findByRole("button", { name: "Undo matching PICKLED BEETS" }));
    expect(await screen.findByText(message)).toBeInTheDocument();
  });

  it("is told on the decided page too", () => {
    const result = { identified_lines: 2, match_undone: { at: "2026-12-30T10:00:00Z", lines: 2 } };
    expect(identifiedNote({ result, for_lines: lines }, "Aged Gouda")).toBe(
      " 2 lines reading PICKLED BEETS still wait in To identify.",
    );
  });
});

describe("a card that didn't load", () => {
  it("says so and can be tried again, rather than looking as if there were no matches", async () => {
    let tries = 0;
    mockApi({
      "GET /auth/me": () => jsonResponse(200, adminUser),
      "GET /health": () => jsonResponse(200, { status: "ok" }),
      "GET /units": () => jsonResponse(200, { items: units }),
      [`GET /products/${flourProductId}`]: () => jsonResponse(200, flourProduct),
      [`GET /products/${flourProductId}/maker-pages`]: () => jsonResponse(200, { items: [] }),
      [`GET /products/${flourProductId}/clip-matches`]: () =>
        ++tries === 1
          ? errorResponse(400, "http_error", "Not now.")
          : jsonResponse(200, { items: [{ ...match, lines: 0 }] }),
    });
    renderApp(`/catalog/products/${flourProductId}`);
    await screen.findByText(/load the lines matched from clipped pages/);
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(/no lines now/)).toBeInTheDocument();
  });
});
