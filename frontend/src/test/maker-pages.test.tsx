// A product clipped from its maker's own page (issue 683). Everything here is invented.
import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { clearClipTarget, setClipTarget } from "../lib/clipFor";
import { flourProduct, flourProductId, units } from "./catalog-fixtures";
import {
  adminUser,
  errorResponse,
  jsonResponse,
  mockApi,
  renderApp,
  type RecordedCall,
} from "./helpers";

const URL = "https://larkspur.example.test/shop/stone-cut-oats";
const id = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9c03";
const clip = {
  page_url: URL,
  canonical_url: null,
  title: "Stone-cut Oats 500 g",
  meta: { "og:site_name": "Larkspur Foods" },
  structured_data: [],
  dom_text: "",
  image_urls: [],
  images: [],
  clip_version: 99,
};
const makerPage = {
  name: "Larkspur Foods",
  url: URL,
  price: { amount: "6.25", qty: "1", unit: "each" },
};

const signedIn = {
  "GET /auth/me": () => jsonResponse(200, adminUser),
  "GET /health": () => jsonResponse(200, { status: "ok" }),
};

function clipRoutes(maker: string | null) {
  return {
    ...signedIn,
    "GET /vendors": () => jsonResponse(200, { items: [] }),
    "POST /product-captures/address": () =>
      jsonResponse(200, {
        vendor: null,
        canonical_url: URL,
        title: null,
        item_number: null,
        maker,
      }),
    "POST /product-captures": () => jsonResponse(201, { id }),
  };
}

const saved = (calls: RecordedCall[]) =>
  calls.find((c) => c.method === "POST" && c.path === "/product-captures")?.body as
    Record<string, unknown> | undefined;

describe("clipping a maker's own page", () => {
  const opener = { postMessage: vi.fn() };
  const setOpener = (value: unknown) =>
    Object.defineProperty(window, "opener", { value, configurable: true, writable: true });
  beforeEach(() => {
    opener.postMessage.mockClear();
    setOpener(opener);
  });
  afterEach(() => setOpener(null));

  async function open(maker: string | null) {
    const calls = mockApi(clipRoutes(maker));
    renderApp("/capture/clip");
    await waitFor(() => expect(opener.postMessage).toHaveBeenCalled());
    const event = new MessageEvent("message", { data: { type: "kerp-clip", payload: clip } });
    Object.defineProperty(event, "source", { value: opener });
    act(() => {
      window.dispatchEvent(event);
    });
    return calls;
  }

  it("asks whose page it is, and offers the site's name as the maker", async () => {
    const user = userEvent.setup();
    const calls = await open(null);
    await user.click(await screen.findByRole("checkbox", { name: /The maker's own page/ }));
    const name = screen.getByRole("textbox", { name: /Who makes it/ });
    expect(name).toHaveValue("Larkspur Foods");
    expect(screen.getByLabelText("Which vendor is this?")).toBeDisabled();

    await user.clear(name);
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    await user.type(name, "Larkspur Mill");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(saved(calls)).toMatchObject({ maker: "Larkspur Mill" }));
    expect(saved(calls)).not.toHaveProperty("vendor_id");
    expect(saved(calls)).not.toHaveProperty("without_store");
  });

  it("is for the marked receipt line by default", async () => {
    setClipTarget({
      vendor_id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9c10",
      vendor_name: "Juniper Market",
      raw_text_norm: "STONE OATS",
      line_count: 1,
    });
    await open("Larkspur Foods");
    expect(await screen.findByRole("checkbox", { name: /Use for STONE OATS/ })).toBeChecked();
    clearClipTarget();
  });

  it("is one answer at a time", async () => {
    const user = userEvent.setup();
    const calls = await open(null);
    await user.click(await screen.findByRole("checkbox", { name: /The maker's own page/ }));
    await user.click(screen.getByRole("checkbox", { name: /Save without a store/ }));
    expect(screen.getByRole("checkbox", { name: /The maker's own page/ })).not.toBeChecked();
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(saved(calls)).toMatchObject({ without_store: true }));
    expect(saved(calls)).not.toHaveProperty("maker");
  });

  it("knows the site's maker the next time, and lets it be changed", async () => {
    const user = userEvent.setup();
    const calls = await open("Larkspur Foods");
    expect(await screen.findByText(/From Larkspur Foods, its maker/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
    await user.click(screen.getByRole("button", { name: "Change" }));
    expect(screen.getByText("Not one of your vendors.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    await user.click(screen.getByRole("checkbox", { name: /Save without a store/ }));
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(saved(calls)).toMatchObject({ without_store: true }));
  });
});

describe("a maker's page in the app", () => {
  it("shows the maker and its price for reference in review, with nothing to record", async () => {
    mockApi({
      ...signedIn,
      "GET /units": () => jsonResponse(200, { items: units }),
      "GET /product-proposals": () => jsonResponse(200, { items: [], counts: {} }),
      [`GET /product-proposals/${id}`]: () =>
        jsonResponse(200, {
          id,
          kind: "new_product",
          status: "pending",
          product_id: null,
          capture: { id, channel: "clip", source_url: URL, captured_at: "2026-12-30T10:00:00Z" },
          fields: {
            title: { value: "Stone-cut Oats", source: "page_data", alternatives: [] },
            brand: { value: "Larkspur Foods", source: "manufacturer", alternatives: [] },
          },
          match: { strong: null, candidates: [], preselect: null },
          listing: null,
          vendor: null,
          maker: makerPage,
          price: null,
          photos: [],
          jobs: [],
          decided_at: null,
          result: null,
          created_at: "2026-12-30T10:00:00Z",
        }),
    });
    renderApp(`/catalog/products/review/${id}`);
    expect(await screen.findByText(/From Larkspur Foods, its maker/)).toBeInTheDocument();
    expect(screen.getByText(/Larkspur Foods sells it for \$6\.25/)).toBeInTheDocument();
    expect(screen.queryByText("Record this posted price")).not.toBeInTheDocument();
  });

  const proposal = (over: Record<string, unknown> = {}) => ({
    id,
    kind: "new_product",
    status: "pending",
    product_id: null,
    capture: { id, channel: "clip", source_url: URL, captured_at: "2026-12-30T10:00:00Z" },
    fields: {
      title: { value: "Stone-cut Oats", source: "page_data", via: "maker", alternatives: [] },
    },
    match: { strong: null, candidates: [], preselect: null },
    listing: null,
    vendor: null,
    maker: makerPage,
    price: null,
    photos: [],
    jobs: [],
    decided_at: null,
    result: null,
    created_at: "2026-12-30T10:00:00Z",
    ...over,
  });

  it("offers the receipt line's store, and a similar product to add the details to", async () => {
    const store = { id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9c10", name: "Juniper Market" };
    const similar = { product_id: flourProductId, name: "Oats", brand: null, score: "0.6" };
    const calls = mockApi({
      ...signedIn,
      "GET /units": () => jsonResponse(200, { items: units }),
      "GET /vendors": () => jsonResponse(200, { items: [] }),
      "GET /product-proposals": () => jsonResponse(200, { items: [], counts: {} }),
      [`GET /products/${flourProductId}`]: () => jsonResponse(200, flourProduct),
      [`GET /product-proposals/${id}`]: () =>
        jsonResponse(
          200,
          proposal({
            maker: { ...makerPage, bought_at: store },
            match: { strong: null, candidates: [similar], preselect: null },
          }),
        ),
      [`POST /product-proposals/${id}/accept`]: () =>
        jsonResponse(200, proposal({ status: "accepted", result: {} })),
    });
    const user = userEvent.setup();
    renderApp(`/catalog/products/review/${id}`);
    await user.click(await screen.findByRole("radio", { name: /^Add these details to Oats/ }));
    expect(screen.getByLabelText(/Where do you buy it/)).toHaveValue(store.id);
    await user.click(screen.getByRole("button", { name: "Accept" }));
    await waitFor(() =>
      expect(calls.find((c) => c.path.endsWith("/accept"))?.body).toMatchObject({
        action: "update",
        product_id: flourProductId,
        bought_at_vendor_id: store.id,
        record_price: false,
      }),
    );
  });

  it("says when the maker's page could not be loaded", async () => {
    mockApi({
      ...signedIn,
      "GET /units": () => jsonResponse(200, { items: units }),
      [`GET /products/${flourProductId}`]: () => jsonResponse(200, flourProduct),
      [`GET /products/${flourProductId}/maker-pages`]: () =>
        errorResponse(400, "http_error", "Not now."),
    });
    renderApp(`/catalog/products/${flourProductId}`);
    expect(await screen.findByText(/load the maker's page\. Not now/)).toBeInTheDocument();
  });

  it("lists the maker's page on the product", async () => {
    mockApi({
      ...signedIn,
      "GET /units": () => jsonResponse(200, { items: units }),
      [`GET /products/${flourProductId}`]: () => jsonResponse(200, flourProduct),
      [`GET /products/${flourProductId}/maker-pages`]: () =>
        jsonResponse(200, { items: [{ ...makerPage, last_captured_at: "2026-12-30T10:00:00Z" }] }),
      [`GET /products/${flourProductId}/clip-matches`]: () =>
        errorResponse(500, "http_error", "Not now."),
    });
    renderApp(`/catalog/products/${flourProductId}`);
    expect(await screen.findByRole("link", { name: /Larkspur Foods.s page/ })).toHaveAttribute(
      "href",
      URL,
    );
    expect(screen.getByText(/own price was \$6\.25\. Not a store's price/)).toBeInTheDocument();
  });
});
