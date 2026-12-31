import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import {
  adminUser,
  jsonResponse,
  mockApi,
  renderApp,
  type RecordedCall,
  type RouteHandler,
} from "./helpers";
import { manualPurchase } from "./purchase-fixtures";

// Spec 10, Shop: purchases, and UI-3.22: find a store or item, and sort by Date,
// Where and Total, both on the server and kept in the URL (issue 292).

function routes(list: RouteHandler) {
  return {
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok" }),
    "GET /inbox": () =>
      jsonResponse(200, { items: [], reading: { count: 0, oldest_at: null, stalled: false } }),
    "GET /purchases": list,
    "GET /ingest-jobs": () => jsonResponse(200, { items: [] }),
  };
}

const listCalls = (calls: RecordedCall[]) =>
  calls.filter(
    (c) => c.method === "GET" && c.path.split("?")[0] === "/purchases" && !c.query.get("status"),
  );

describe("purchases: find and sort (UI-3.22)", () => {
  it("searches on the server, says how many match, and clears a search that found nothing", async () => {
    const calls = mockApi(
      routes((call) =>
        call.query.get("q") === "blueberries"
          ? jsonResponse(200, { items: [manualPurchase], next_cursor: null })
          : call.query.get("q")
            ? jsonResponse(200, { items: [], next_cursor: null })
            : jsonResponse(200, { items: [manualPurchase], next_cursor: null }),
      ),
    );
    const user = userEvent.setup();
    renderApp("/shop/purchases");
    await screen.findByRole("table", { name: "Purchases" });

    await user.type(screen.getByLabelText("Find a store or item"), "blueberries");
    expect(await screen.findByText("1 purchase matches “blueberries”.")).toBeInTheDocument();
    await waitFor(() =>
      expect(listCalls(calls).some((c) => c.query.get("q") === "blueberries")).toBe(true),
    );

    await user.clear(screen.getByLabelText("Find a store or item"));
    await user.type(screen.getByLabelText("Find a store or item"), "kumquat");
    const empty = await screen.findByRole("region", { name: "No purchases match “kumquat”" });
    expect(screen.queryByRole("region", { name: "No purchases yet" })).toBeNull();
    await user.click(within(empty).getByRole("button", { name: "Clear search" }));
    expect(await screen.findByRole("table", { name: "Purchases" })).toBeInTheDocument();
    expect(screen.getByLabelText("Find a store or item")).toHaveValue("");
  });

  it("doesn't count the rows kept on screen as the new search's matches (issue 304)", async () => {
    // Made before the request: "Finding…" can show before the request is sent, and
    // an answer given in between would otherwise go nowhere.
    let answer: (r: Response) => void = () => {};
    const answered = new Promise<Response>((resolve) => {
      answer = resolve;
    });
    mockApi(
      routes((call) =>
        call.query.get("q") === "blueberries"
          ? answered
          : jsonResponse(200, { items: [manualPurchase], next_cursor: null }),
      ),
    );
    const user = userEvent.setup();
    renderApp("/shop/purchases");
    await screen.findByRole("table", { name: "Purchases" });

    await user.type(screen.getByLabelText("Find a store or item"), "blueberries");
    // Typing is slow on a loaded runner, and the debounced search follows it: give
    // both waits room rather than the default second.
    expect(
      await screen.findByText("Finding “blueberries”…", {}, { timeout: 5000 }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/match(es)? “blueberries”/)).toBeNull();
    answer(jsonResponse(200, { items: [], next_cursor: null }));
    expect(
      await screen.findByRole(
        "region",
        { name: "No purchases match “blueberries”" },
        { timeout: 5000 },
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("0 purchases match “blueberries”.")).toBeInTheDocument();
    // The test's own waits allow 5 s each, so it can't be held to vitest's 5 s
    // default as a whole: it timed out in CI with both waits still inside theirs.
  }, 15000);

  it("sorts by a heading on the server, marks it with aria-sort, and reverses on a second click", async () => {
    const calls = mockApi(
      routes(() => jsonResponse(200, { items: [manualPurchase], next_cursor: null })),
    );
    const user = userEvent.setup();
    renderApp("/shop/purchases");
    await screen.findByRole("table", { name: "Purchases" });
    const heading = (name: string) =>
      within(screen.getByRole("table", { name: "Purchases" })).getByRole("columnheader", {
        name: new RegExp(`^${name}`),
      });
    expect(heading("Date")).toHaveAttribute("aria-sort", "descending");
    expect(heading("Total")).toHaveAttribute("aria-sort", "none");
    // The default order sends no sort at all.
    expect(listCalls(calls).every((c) => !c.query.get("sort"))).toBe(true);

    await user.click(within(heading("Total")).getByRole("button", { name: /Total/ }));
    await waitFor(() =>
      expect(
        listCalls(calls).some(
          (c) => c.query.get("sort") === "total" && c.query.get("dir") === "desc",
        ),
      ).toBe(true),
    );
    expect(heading("Total")).toHaveAttribute("aria-sort", "descending");
    expect(heading("Date")).toHaveAttribute("aria-sort", "none");

    await user.click(within(heading("Total")).getByRole("button", { name: /Total/ }));
    await waitFor(() =>
      expect(
        listCalls(calls).some(
          (c) => c.query.get("sort") === "total" && c.query.get("dir") === "asc",
        ),
      ).toBe(true),
    );
    expect(heading("Total")).toHaveAttribute("aria-sort", "ascending");

    // Where starts A to Z.
    await user.click(within(heading("Where")).getByRole("button", { name: /Where/ }));
    await waitFor(() =>
      expect(
        listCalls(calls).some(
          (c) => c.query.get("sort") === "where" && c.query.get("dir") === "asc",
        ),
      ).toBe(true),
    );
  });

  it("opens with the sort and search kept in the address", async () => {
    const calls = mockApi(
      routes(() => jsonResponse(200, { items: [manualPurchase], next_cursor: null })),
    );
    renderApp("/shop/purchases?q=honey&sort=where&dir=desc");
    const table = await screen.findByRole("table", { name: "Purchases" });
    expect(within(table).getByRole("columnheader", { name: /^Where/ })).toHaveAttribute(
      "aria-sort",
      "descending",
    );
    expect(screen.getByLabelText("Find a store or item")).toHaveValue("honey");
    expect(
      listCalls(calls).some(
        (c) =>
          c.query.get("q") === "honey" &&
          c.query.get("sort") === "where" &&
          c.query.get("dir") === "desc",
      ),
    ).toBe(true);
  });
});

describe("purchases: the find field and the URL", () => {
  it("keeps every letter when the typist pauses about as long as the debounce (issue 401)", async () => {
    const calls = mockApi(
      routes(() => jsonResponse(200, { items: [manualPurchase], next_cursor: null })),
    );
    // A key lands just after the debounce settles, before its URL write renders.
    const user = userEvent.setup({ delay: 305 });
    renderApp("/shop/purchases");
    await screen.findByRole("table", { name: "Purchases" });

    await user.type(screen.getByLabelText("Find a store or item"), "blueberries");
    expect(screen.getByLabelText("Find a store or item")).toHaveValue("blueberries");
    await waitFor(() =>
      expect(listCalls(calls).some((c) => c.query.get("q") === "blueberries")).toBe(true),
    );
    expect(screen.getByLabelText("Find a store or item")).toHaveValue("blueberries");
  }, 15000);
});
