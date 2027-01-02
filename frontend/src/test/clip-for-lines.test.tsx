// A page clipped for waiting receipt lines (04, 2D). Every store, item and address is invented.
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ToIdentifyGroup } from "../api/toIdentify";
import { identifiedNote } from "../components/catalog/ProposalStatusNotice";
import { clearClipTarget, readClipTarget, setClipTarget } from "../lib/clipFor";
import { units } from "./catalog-fixtures";
import { chainVendor, chainVendorId } from "./geo-fixtures";
import { adminUser, jsonResponse, mockApi, renderApp } from "./helpers";

const STORE = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9c10";
const OTHER = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9c11";
const PAGE = "https://shop.example.test/p/rolled-oats-500g-77123";
const clip = {
  page_url: PAGE,
  canonical_url: PAGE,
  title: "Rolled Oats 500g",
  meta: {},
  structured_data: [],
  dom_text: "Rolled Oats 500g",
  image_urls: [],
  images: [],
};
const target = {
  vendor_id: STORE,
  vendor_name: "Juniper Market",
  raw_text_norm: "HC ROLLED OATS",
  line_count: 2,
};

let opener: { postMessage: ReturnType<typeof vi.fn> };
function setOpener(value: unknown) {
  Object.defineProperty(window, "opener", { value, configurable: true, writable: true });
}
function deliver(data: unknown, source: unknown) {
  const event = new MessageEvent("message", { data });
  Object.defineProperty(event, "source", { value: source });
  act(() => {
    window.dispatchEvent(event);
  });
}

function clipRoutes(
  storeId: string,
  known?: { product_id: string; name: string },
  check: () => Response = () => jsonResponse(200, { title: "Rolled Oats 500g", shares_word: true }),
) {
  return {
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok" }),
    "POST /product-captures/address": () =>
      jsonResponse(200, {
        vendor: { id: storeId, name: "Some Market" },
        canonical_url: PAGE,
        title: "Rolled oats 500g",
        item_number: "77123",
        known: known ? { ...known, reason: "listing" } : null,
      }),
    "POST /product-captures/line-check": check,
    "POST /product-captures": () =>
      jsonResponse(201, { id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9c01" }),
    "POST /to-identify/apply": () => jsonResponse(200, { applied: 2 }),
  };
}

async function openClip(user: ReturnType<typeof userEvent.setup>) {
  renderApp("/capture/clip");
  await waitFor(() => expect(opener.postMessage).toHaveBeenCalled());
  deliver({ type: "kerp-clip", payload: clip }, opener);
  await screen.findByText("Rolled Oats 500g");
  return user;
}

beforeEach(() => {
  opener = { postMessage: vi.fn() };
  setOpener(opener);
  clearClipTarget();
});
afterEach(() => {
  setOpener(null);
  clearClipTarget();
});

describe("the clip target", () => {
  it("is read back while fresh, and not once stale or malformed", () => {
    setClipTarget(target);
    expect(readClipTarget()).toMatchObject(target);
    expect(readClipTarget(Date.now() + 3 * 60 * 60 * 1000)).toBeNull();
    localStorage.setItem("kerp.clipFor", '{"vendor_id": 3}');
    expect(readClipTarget()).toBeNull();
    localStorage.setItem("kerp.clipFor", "not json");
    expect(readClipTarget()).toBeNull();
  });
});

describe("a clip for marked lines", () => {
  it("is for them by default on their store's page, and says so in the capture", async () => {
    setClipTarget(target);
    const calls = mockApi(clipRoutes(STORE));
    const user = await openClip(userEvent.setup());
    const box = await screen.findByRole("checkbox", { name: /Use for HC ROLLED OATS/ });
    await waitFor(() => expect(box).toBeChecked());
    await user.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByText(/Saved ·/);
    const posted = calls.find((c) => c.path === "/product-captures");
    expect(posted?.body).toMatchObject({
      for_lines: { vendor_id: STORE, raw_text_norm: "HC ROLLED OATS" },
    });
    expect(readClipTarget()).toBeNull();
  });

  it("is not for them on another store's page unless ticked", async () => {
    setClipTarget(target);
    const calls = mockApi(clipRoutes(OTHER));
    const user = await openClip(userEvent.setup());
    await screen.findByText("From Some Market");
    expect(screen.getByRole("checkbox", { name: /Use for HC ROLLED OATS/ })).not.toBeChecked();
    await user.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByText(/Saved ·/);
    const posted = calls.find((c) => c.path === "/product-captures");
    expect((posted?.body as { for_lines?: unknown }).for_lines).toBeUndefined();
    expect(readClipTarget()).not.toBeNull();
  });

  it("identifies the lines as a product the page already is, without saving", async () => {
    setClipTarget(target);
    const productId = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9c20";
    const calls = mockApi(clipRoutes(STORE, { product_id: productId, name: "Rolled oats" }));
    const user = await openClip(userEvent.setup());
    await user.click(
      await screen.findByRole("button", { name: "Use Rolled oats for HC ROLLED OATS" }),
    );
    expect(
      await screen.findByText("Matched 2 lines reading HC ROLLED OATS to Rolled oats."),
    ).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/to-identify/apply")?.body).toEqual({
      vendor_id: STORE,
      raw_text_norm: "HC ROLLED OATS",
      product_id: productId,
    });
    expect(calls.some((c) => c.path === "/product-captures")).toBe(false);
  });
});

describe("a page about something else than the marked lines", () => {
  const other = () => jsonResponse(200, { title: "Aged Gouda", shares_word: false });

  it("says both and saves for the line only when told to", async () => {
    setClipTarget(target);
    const calls = mockApi(clipRoutes(STORE, undefined, other));
    const user = await openClip(userEvent.setup());
    const warning = await screen.findByRole("group", { name: /may be about something else/ });
    expect(warning).toHaveTextContent("This page says Aged Gouda. The line says HC ROLLED OATS.");
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    expect(screen.queryByRole("checkbox", { name: /Use for/ })).toBeNull();
    await user.click(within(warning).getByRole("button", { name: "Save for this line anyway" }));
    await screen.findByText(/Saved ·/);
    expect(calls.find((c) => c.path === "/product-captures")?.body).toMatchObject({
      for_lines: { vendor_id: STORE, raw_text_norm: "HC ROLLED OATS" },
    });
    expect(calls.find((c) => c.path === "/product-captures/line-check")?.body).toEqual({
      page_url: PAGE,
      title: "Rolled Oats 500g",
      meta: {},
      structured_data: [],
      for_lines: { vendor_id: STORE, raw_text_norm: "HC ROLLED OATS" },
    });
  });

  it("saves without the line, which stays marked", async () => {
    setClipTarget(target);
    const calls = mockApi(clipRoutes(STORE, undefined, other));
    const user = await openClip(userEvent.setup());
    await user.click(await screen.findByRole("button", { name: "Save without the line" }));
    await screen.findByText(/Saved ·/);
    const posted = calls.find((c) => c.path === "/product-captures");
    expect((posted?.body as { for_lines?: unknown }).for_lines).toBeUndefined();
    expect(posted?.body).toMatchObject({
      not_for_lines: { vendor_id: STORE, raw_text_norm: "HC ROLLED OATS" },
    });
    expect(readClipTarget()).not.toBeNull();
  });

  it("doesn't wait long for a check that stalls", async () => {
    setClipTarget(target);
    const routes = clipRoutes(STORE);
    mockApi({
      ...routes,
      "POST /product-captures/line-check": () => new Promise<Response>(() => undefined),
    });
    await openClip(userEvent.setup());
    await waitFor(() => expect(screen.getByRole("button", { name: "Save" })).toBeEnabled(), {
      timeout: 4500,
    });
  }, 10_000);

  it("doesn't warn on another store's page until the lines are ticked", async () => {
    setClipTarget(target);
    mockApi(clipRoutes(OTHER, undefined, other));
    const user = await openClip(userEvent.setup());
    const box = await screen.findByRole("checkbox", { name: /Use for HC ROLLED OATS/ });
    expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
    await user.click(box);
    expect(screen.getByRole("button", { name: "Save without the line" })).toBeEnabled();
  });

  it("saves as before when the check can't be made", async () => {
    setClipTarget(target);
    mockApi(
      clipRoutes(STORE, undefined, () =>
        jsonResponse(500, { error: { code: "internal", message: "" } }),
      ),
    );
    await openClip(userEvent.setup());
    expect(await screen.findByRole("checkbox", { name: /Use for HC ROLLED OATS/ })).toBeChecked();
    expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
  });
});

function group(extra: Partial<ToIdentifyGroup> = {}): ToIdentifyGroup {
  return {
    vendor: { id: chainVendorId, name: chainVendor.name },
    raw_text_norm: "HC ROLLED OATS",
    line_count: 2,
    lines: [
      {
        line_id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f8202",
        purchase_id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f8004",
        raw_text: "HC ROLLED OATS",
        purchased_at: "2026-09-20T18:05:00Z",
        line_total: "3.49",
        qty: "1",
        unit: "each",
      },
    ],
    ...extra,
  };
}

function queueRoutes(items: ToIdentifyGroup[]) {
  return {
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok" }),
    "GET /units": () => jsonResponse(200, { items: units }),
    "GET /ingredients": () => jsonResponse(200, { items: [], next_cursor: null }),
    "GET /products/search": () => jsonResponse(200, { items: [] }),
    "GET /to-identify": () => jsonResponse(200, { items }),
  };
}

describe("a card's clip", () => {
  it("marks the group the next clipped page is for", async () => {
    setOpener(null);
    mockApi(queueRoutes([group()]));
    const user = userEvent.setup();
    renderApp("/shop/receipts/identify");
    const card = await screen.findByRole("group", { name: `${chainVendor.name}: HC ROLLED OATS` });
    await user.click(
      within(card).getByRole("button", { name: "Clip a product page for these lines" }),
    );
    expect(
      within(card).getByText("The next product page you clip is for these lines."),
    ).toBeInTheDocument();
    expect(readClipTarget()).toMatchObject({
      vendor_id: chainVendorId,
      raw_text_norm: "HC ROLLED OATS",
      line_count: 2,
    });
  });

  it("links the page clipped for it that waits for review", async () => {
    setOpener(null);
    const waiting = { id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9c01", title: "Rolled Oats 500g" };
    mockApi(queueRoutes([group({ waiting_proposal: waiting })]));
    renderApp("/shop/receipts/identify");
    const card = await screen.findByRole("group", { name: `${chainVendor.name}: HC ROLLED OATS` });
    expect(card).toHaveTextContent("Clipped: Rolled Oats 500g, waiting for review");
    expect(within(card).getByRole("link", { name: "Review it" })).toHaveAttribute(
      "href",
      `/catalog/products/review/${waiting.id}`,
    );
    expect(within(card).queryByRole("button", { name: /Clip a product page/ })).toBeNull();
  });
});

describe("reviewing a page about something else than its lines", () => {
  const id = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9c02";
  const productId = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9c21";
  const lines = {
    vendor_id: STORE,
    vendor_name: "Juniper Market",
    raw_text_norm: "PICKLED BEETS",
    waiting: 2,
    shares_word: false,
  };
  const waiting = {
    id,
    kind: "product_update",
    status: "pending",
    product_id: productId,
    capture: null,
    fields: { title: { value: "Aged Gouda", source: "page_data", alternatives: [] } },
    match: {
      strong: { product_id: productId, reason: "listing" },
      candidates: [],
      preselect: `update:${productId}`,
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
  const reviewRoutes = (proposal: object) => ({
    ...queueRoutes([]),
    [`GET /product-proposals/${id}`]: () => jsonResponse(200, proposal),
    "GET /product-proposals": () => jsonResponse(200, { items: [], counts: {} }),
    [`POST /product-proposals/${id}/accept`]: () =>
      jsonResponse(200, { ...waiting, status: "accepted", result: { product_id: productId } }),
  });

  it("warns beside Accept and leaves the lines alone unless told otherwise", async () => {
    setOpener(null);
    const calls = mockApi(reviewRoutes(waiting));
    const user = userEvent.setup();
    renderApp(`/catalog/products/review/${id}`);
    const warning = await screen.findByRole("group", { name: /may be about something else/ });
    expect(warning).toHaveTextContent(
      "This page says Aged Gouda. The lines it was clipped for say PICKLED BEETS.",
    );
    expect(screen.queryByText(/accepting also identifies/)).toBeNull();
    const box = within(warning).getByRole("checkbox", {
      name: "Match these 2 lines at Juniper Market to it anyway",
    });
    expect(box).not.toBeChecked();
    await user.click(screen.getByRole("button", { name: "Accept" }));
    await waitFor(() =>
      expect(calls.find((c) => c.path.endsWith("/accept"))?.body).toMatchObject({
        match_lines: false,
      }),
    );
  });

  it("matches them when told to, and without asking when a word is shared", async () => {
    setOpener(null);
    for (const shares_word of [false, true]) {
      const calls = mockApi(reviewRoutes({ ...waiting, for_lines: { ...lines, shares_word } }));
      const user = userEvent.setup();
      const { unmount } = renderApp(`/catalog/products/review/${id}`);
      const accept = await screen.findByRole("button", { name: "Accept" });
      if (shares_word) expect(screen.getByText(/accepting also identifies/)).toBeInTheDocument();
      else await user.click(screen.getByRole("checkbox", { name: /Match these 2 lines/ }));
      await user.click(accept);
      await waitFor(() =>
        expect(calls.find((c) => c.path.endsWith("/accept"))?.body).toMatchObject({
          match_lines: true,
        }),
      );
      unmount();
    }
  });
});

describe("after accepting a page clipped for lines", () => {
  const lines = {
    vendor_id: STORE,
    vendor_name: "Juniper Market",
    raw_text_norm: "PICKLED BEETS",
    waiting: 0,
  };
  it("says what was matched to what, or what still waits", () => {
    const note = (n: number | undefined, waiting = 0) =>
      identifiedNote(
        { result: { identified_lines: n }, for_lines: { ...lines, waiting } },
        "Aged Gouda",
      );
    expect(note(2)).toBe(" Matched 2 lines reading PICKLED BEETS to Aged Gouda.");
    expect(note(1)).toBe(" Matched 1 line reading PICKLED BEETS to Aged Gouda.");
    expect(note(0)).toBe("");
    expect(note(undefined, 1)).toBe(" 1 line reading PICKLED BEETS still waits in To identify.");
    expect(identifiedNote({ result: null, for_lines: null }, "Aged Gouda")).toBe("");
  });
});
