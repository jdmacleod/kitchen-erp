// What Commit says is wrong with a draft, and what committing does (issue 700).
import { describe, expect, it } from "vitest";
import type { Purchase } from "../api/purchases";
import { commitEffect, commitProblem, PANEL } from "../lib/commitProblem";
import { aliasLine, receiptPurchase } from "./purchase-fixtures";

const ROW = "FERNLEAF BASIL 0.89";

/** One line of $4.99 against the total given. */
function draft(total: string, extra: Partial<Purchase> = {}): Purchase {
  return {
    ...receiptPurchase,
    flags: [],
    tax: null,
    total,
    computed_total: "4.99",
    lines: [aliasLine],
    ...extra,
  };
}

const problem = (p: Purchase, on: { partial?: boolean; rowsNotRead?: boolean } = {}) =>
  commitProblem(p, {
    lines: p.lines,
    mismatch: true,
    partial: on.partial ?? false,
    rowsNotRead: on.rowsNotRead ?? false,
  });

describe("what is wrong with a draft", () => {
  it("is nothing once the lines match, whatever was not read", () => {
    const p = draft("4.99", { printed_checks: { unread_rows: [ROW] } });
    expect(problem(p, { partial: true, rowsNotRead: true })).toBeNull();
  });

  it("says over when they are over, and leads to why", () => {
    expect(problem(draft("4.00"))).toEqual({
      words: "The lines are $0.99 over the receipt's total.",
      goTo: { panel: PANEL.whyOff, label: "Show why it's off" },
    });
  });

  it("leads to the part that was not read first", () => {
    expect(problem(draft("9.00"), { partial: true, rowsNotRead: true })?.goTo.panel).toBe(
      PANEL.partial,
    );
  });

  it("counts only the rows still waiting for an answer", () => {
    const rows = (rows_not_needed: string[]) =>
      problem(draft("9.00", { printed_checks: { unread_rows: [ROW, ROW], rows_not_needed } }), {
        rowsNotRead: true,
      });
    expect(rows([])?.words).toMatch(/2 printed rows were not read as lines\.$/);
    expect(rows([ROW])?.words).toMatch(/1 printed row was not read as a line\.$/);
    expect(rows([ROW, ROW])?.goTo.panel).toBe(PANEL.whyOff);
  });
});

describe("what committing does", () => {
  it("counts the prices, and the lines that wait for a product", () => {
    expect(commitEffect(draft("4.99"), 1, 0)).toBe("1 price will be added to your price book.");
    expect(commitEffect(draft("4.99"), 0, 2)).toBe(
      "No prices will be added to your price book yet. 2 lines have no product and wait in To identify.",
    );
  });

  it("promises no count on a receipt committed before", () => {
    const again = draft("4.99", { lines: [{ ...aliasLine, observation_id: "seen" }] });
    expect(commitEffect(again, 1, 0)).toMatch(/^Prices that changed/);
  });
});
