import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { WeeklyQuestion } from "../api/weeklyReview";
import { flour, flourProduct, hits, units } from "./catalog-fixtures";
import { adminUser, errorResponse, jsonResponse, mockApi, renderApp } from "./helpers";

// The weekly review (docs/spec/22, UI-11). Everything here is invented.

const vendor = { id: "v-1", name: "Juniper Market" };
const wording = (norm: string) => ({
  vendor,
  raw_text_norm: norm,
  line_count: 1,
  lines: [
    { line_id: `l-${norm}`, purchase_id: "p-1", raw_text: norm, purchased_at: "2026-12-20T18:00:00Z", line_total: "3.00", qty: "1", unit: "each" }, // prettier-ignore
  ],
});
const ask = (
  id: string,
  kind: WeeklyQuestion["kind"],
  subject: string,
  title: string,
): WeeklyQuestion => ({ id, kind, subject, title, where: null, why: "In 2 recipes" });

const OATS = ask("q-1", "identify", "v-1 HC OATS", "HC OATS");
const PACK = ask("q-2", "pack", flourProduct.id, "Bread flour");
const NAME = ask("q-3", "recipe_name", "lantern root", "lantern root");
const PAGE = ask("q-4", "proposal", "pp-1", "Stone-cut oats");

const field = (value: unknown) => ({ value, source: "page_data", alternatives: [] });
const proposal = {
  id: "pp-1",
  kind: "new_product",
  status: "pending",
  product_id: null,
  capture: null,
  fields: { title: field("Stone-cut oats") },
  match: { strong: null, candidates: [], preselect: null },
  listing: null,
  vendor: null,
  price: null,
  photos: [],
  jobs: [],
  decided_at: null,
  result: null,
  created_at: "2026-12-30T10:00:00Z",
};

/** The server's side: it stops asking what has been answered or skipped. */
function open(asked: WeeklyQuestion[], { more = 0, older = 0, over = {} } = {}) {
  let waiting = asked;
  const answered = (id: string) => {
    waiting = waiting.filter((q) => q.id !== id);
  };
  const review = () => jsonResponse(200, { week: "2026-12-28", items: waiting, more, older });
  const calls = mockApi({
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok" }),
    "GET /units": () => jsonResponse(200, { items: units }),
    "GET /vendors": () => jsonResponse(200, { items: [] }),
    "GET /inbox": () =>
      jsonResponse(200, { items: [], reading: { count: 0, oldest_at: null, stalled: false } }),
    "GET /weekly-review": review,
    "POST /weekly-review/more": () => {
      waiting = [NAME];
      return review();
    },
    ...Object.fromEntries(
      asked.map((q) => [
        `POST /weekly-review/${q.id}/skip`,
        () => {
          answered(q.id);
          return new Response(null, { status: 204 });
        },
      ]),
    ),
    "GET /products/search": () => jsonResponse(200, { items: hits }),
    "GET /to-identify": () => jsonResponse(200, { items: [wording("HC OATS"), wording("RYE")] }),
    "POST /to-identify/apply": () => {
      answered("q-1");
      return jsonResponse(200, { applied: 1 });
    },
    "GET /price-book/needs-bridge": () =>
      jsonResponse(200, {
        items: [
          { product: { ...flourProduct, pack_qty: null, pack_unit: null }, ingredient: flour, status: "no_pack", observation_count: 1, latest_observed_at: "2026-12-20T18:00:00Z" }, // prettier-ignore
        ],
      }),
    [`PATCH /products/${flourProduct.id}`]: () => {
      answered("q-2");
      return jsonResponse(200, flourProduct);
    },
    "GET /recipes/resolve": () =>
      jsonResponse(200, {
        items: [
          { name_norm: "lantern root", raw_names: ["lantern root"], recipes: [{ id: "r-1", title: "Stew", path: "stew.cook" }], line_count: 1, proposals: [] }, // prettier-ignore
        ],
        names: 1,
        recipes: 1,
        model_configured: false,
      }),
    "POST /recipes/resolve": () => {
      answered("q-3");
      return jsonResponse(200, { action: "ignored", ingredient: null, lines: 1, recipes: 1, remaining: 0 }); // prettier-ignore
    },
    "GET /product-proposals": () => jsonResponse(200, { items: [proposal], counts: {} }),
    "GET /product-proposals/pp-1": () => jsonResponse(200, proposal),
    "POST /product-proposals/pp-1/reject": () => {
      answered("q-4");
      return jsonResponse(200, { ...proposal, status: "rejected" });
    },
    ...over,
  });
  renderApp("/review");
  return calls;
}

const posted = (calls: ReturnType<typeof mockApi>, path: string) =>
  calls.filter((c) => c.method !== "GET" && c.path === path).map((c) => c.body);

describe("the weekly review", () => {
  it("asks each kind in turn, with its own page's form, and can be finished", async () => {
    const calls = open([OATS, PACK, NAME, PAGE]);
    const user = userEvent.setup();

    await screen.findByRole("heading", { name: "What is “HC OATS”?" });
    expect(screen.getByText("4 questions left · In 2 recipes")).toBeInTheDocument();
    const card = await screen.findByRole("group", { name: "Juniper Market: HC OATS" });
    // One at a time: the other wording on that page isn't this question.
    expect(screen.queryByText("RYE")).not.toBeInTheDocument();
    await user.click(within(card).getByRole("button", { name: "Ignore" }));
    expect(await screen.findByTestId("notice")).toHaveTextContent("Applied to 1 line.");

    await screen.findByRole("heading", { name: "What size is the pack of Bread flour?" });
    await user.type(await screen.findByLabelText("Pack quantity"), "2");
    await user.selectOptions(screen.getByLabelText("Pack unit"), "kg");
    await user.click(screen.getByRole("button", { name: "Save pack" }));
    expect(posted(calls, `/products/${flourProduct.id}`)).toEqual([
      { pack_qty: "2", pack_unit: "kg" },
    ]);

    await screen.findByRole("heading", { name: "Which ingredient is “lantern root”?" });
    await user.click(await screen.findByRole("button", { name: "Not an ingredient" }));

    const last = await screen.findByRole("heading", { name: "Add or update “Stone-cut oats”?" });
    expect(screen.getByText("1 question left · In 2 recipes")).toBeInTheDocument();
    await waitFor(() => expect(last.parentElement).toHaveFocus());
    await user.click(await screen.findByRole("button", { name: "Reject" }));
    await waitFor(() => expect(screen.getByTestId("notice")).toHaveTextContent("Rejected."));
    expect(await screen.findByText("Nothing left to ask")).toBeInTheDocument();
  });

  it("skips until next week, then offers more only when there is more", async () => {
    const calls = open([OATS], { more: 12, older: 1 });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Skip until next week" }));
    expect(await screen.findByText("That's all for this week")).toBeInTheDocument();
    expect(screen.getByText(/1 older question waits on its own page\./)).toBeInTheDocument();
    expect(posted(calls, "/weekly-review/q-1/skip")).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: "Ten more" }));
    await screen.findByRole("heading", { name: "Which ingredient is “lantern root”?" });
  });

  it("moves on from a question answered somewhere else", async () => {
    open([ask("q-9", "identify", "v-1 GONE", "GONE"), NAME]);
    const user = userEvent.setup();
    expect(await screen.findByText("This one was already answered.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Next question" }));
    await screen.findByRole("heading", { name: "Which ingredient is “lantern root”?" });
  });

  it("stays on a wording until all its lines are answered", async () => {
    const two = wording("HC OATS");
    two.lines.push({ ...two.lines[0], line_id: "l-2", line_total: "4.00" });
    let group = { ...two, line_count: 2 };
    const calls = open([OATS, NAME], {
      over: {
        "GET /to-identify": () => jsonResponse(200, { items: [group] }),
        "POST /to-identify/apply": () => {
          group = { ...two, line_count: 1, lines: [two.lines[1]] };
          return jsonResponse(200, { applied: 1 });
        },
      },
    });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("checkbox", { name: "Apply to all 2" }));
    await user.click(screen.getByRole("button", { name: "Ignore" }));
    await waitFor(() => expect(screen.queryByRole("checkbox")).not.toBeInTheDocument());
    expect(screen.getByRole("heading", { name: "What is “HC OATS”?" })).toBeInTheDocument();
    expect(screen.getByText(/2 questions left/)).toBeInTheDocument();
    expect(posted(calls, "/to-identify/apply")).toMatchObject([{ line_ids: ["l-HC OATS"] }]);
  });

  it("offers the way on when someone else decides the product being looked at", async () => {
    let status = "pending";
    open([PAGE, NAME], {
      over: { "GET /product-proposals/pp-1": () => jsonResponse(200, { ...proposal, status }) },
    });
    await screen.findByRole("button", { name: "Reject" });
    status = "rejected";
    fireEvent(window, new Event("visibilitychange"));
    await userEvent.click(await screen.findByRole("button", { name: "Next question" }));
    await screen.findByRole("heading", { name: "Which ingredient is “lantern root”?" });
  });

  it("never shows a failure as an empty review", async () => {
    open([], { over: { "GET /weekly-review": () => errorResponse(500, "oops", "It broke.") } });
    expect(await screen.findByText(/Couldn’t load this week's questions/)).toBeInTheDocument();
    expect(screen.queryByText("Nothing left to ask")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("says so when one question's details can't be loaded, and can still skip it", async () => {
    open([OATS], { over: { "GET /to-identify": () => errorResponse(500, "oops", "It broke.") } });
    expect(await screen.findByText(/Couldn’t load the receipt lines/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Skip until next week" }));
    expect(await screen.findByText("Nothing left to ask")).toBeInTheDocument();
  });
});
