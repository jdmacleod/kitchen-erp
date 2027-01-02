import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { FilingTrial } from "../api/filingTrial";
import { adminUser, errorResponse, jsonResponse, mockApi, renderApp } from "./helpers";

const empty: FilingTrial = {
  target: 30,
  in_a_row: 0,
  checked: 0,
  met: 0,
  waiting: 0,
  amounts_changed: 0,
  phone_only: 0,
  wrong: [],
  missed: {},
};

function mount(trial: () => Response) {
  mockApi({
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok" }),
    "GET /inbox": () =>
      jsonResponse(200, { items: [], reading: { count: 0, oldest_at: null, stalled: false } }),
    "GET /receipt-filing/trial": trial,
  });
  renderApp("/settings/system");
}

describe("the filing trial on System (22, 2Z)", () => {
  it("says nothing is filed, and that none are checked yet", async () => {
    mount(() => jsonResponse(200, empty));
    expect(await screen.findByText("Trial: 0 of 30 in a row")).toBeInTheDocument();
    expect(screen.getByText(/Nothing is filed for you/)).toBeInTheDocument();
    expect(screen.getByText(/No receipts checked yet/)).toBeInTheDocument();
  });

  it("shows the count, why others missed, and what differed in each wrong one", async () => {
    mount(() =>
      jsonResponse(200, {
        ...empty,
        in_a_row: 12,
        checked: 20,
        met: 15,
        waiting: 2,
        amounts_changed: 1,
        phone_only: 3,
        missed: { store: 5, flags: 1 },
        wrong: [
          { purchase_id: "p1", differed: ["store", "date"], decided_at: "2026-05-02T18:00:00Z" },
        ],
      } satisfies FilingTrial),
    );
    expect(await screen.findByText("Trial: 12 of 30 in a row")).toBeInTheDocument();
    expect(
      screen.getByText("20 receipts checked, 15 met the bar, 2 of those not committed yet."),
    ).toBeInTheDocument();
    expect(screen.getByText("store not certain: 5")).toBeInTheDocument();
    expect(screen.getByText(/3 receipts missed it only because a phone/)).toBeInTheDocument();
    expect(screen.getByText(/changed on 1 receipt\. That/)).toBeInTheDocument();
    expect(screen.getByText("you changed the store and the date")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^Committed/ })).toHaveAttribute(
      "href",
      "/shop/purchases/p1",
    );
  });

  it("offers nothing to turn on once the trial has passed", async () => {
    mount(() => jsonResponse(200, { ...empty, in_a_row: 34, checked: 34, met: 34 }));
    expect(await screen.findByText("Trial: 30 of 30 in a row")).toBeInTheDocument();
    expect(screen.getByText(/you still commit each one/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /turn on/i })).not.toBeInTheDocument();
  });

  it("shows an error as an error", async () => {
    mount(() => errorResponse(500, "internal", "Something went wrong."));
    expect(await screen.findByText("Something went wrong.")).toBeInTheDocument();
    expect(screen.queryByText(/No receipts checked/)).not.toBeInTheDocument();
  });
});
