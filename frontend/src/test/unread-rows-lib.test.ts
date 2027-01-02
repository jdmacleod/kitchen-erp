// What a row not read as a line probably is, from the receipt's own figures (676).
import { describe, expect, it } from "vitest";
import type { Purchase } from "../api/purchases";
import { needsYou } from "../components/purchases/needsYou";
import { checks, linesMatch } from "../lib/reconcile";
import { rowChoices, rowReading, unreadRows } from "../lib/unreadRows";
import { aliasLine, receiptPurchase } from "./purchase-fixtures";

function bought(total: string, extra: Partial<Purchase> = {}): Purchase {
  return {
    ...receiptPurchase,
    flags: [],
    tax: null,
    total,
    computed_total: "4.99",
    lines: [aliasLine],
    printed_checks: { unread_rows: ["FERNLEAF BASIL 0.89"] },
    ...extra,
  };
}

const read = (p: Purchase) => {
  const rows = unreadRows(p, p.lines);
  return rowReading(p, rows, rows[0])?.words ?? null;
};

describe("rows not read", () => {
  it("is a purchase when it is what the lines are short of", () => {
    expect(read(bought("5.88"))).toMatch(/as a purchase makes the lines match/);
  });

  it("is a saving when it is what the lines are over by, and then comes off", () => {
    const p = bought("4.10");
    expect(read(p)).toMatch(/as a saving makes the lines match/);
    const saving = rowChoices(p, unreadRows(p, p.lines)[0])[1];
    expect(saving.input.in_price).toBeUndefined();
    expect(saving.effect).toBe("As a saving, the lines come to $4.10, the receipt's total.");
  });

  it("offers a saving that comes off the total even while the lines are short", () => {
    const p = bought("7.00");
    const choices = rowChoices(p, unreadRows(p, p.lines)[0]);
    expect(choices.map((c) => [c.kind, c.input.in_price ?? false])).toEqual([
      ["purchase", false],
      ["saving", false],
      ["saving_in_price", true],
    ]);
  });

  it("says nothing when the figures don't", () => {
    expect(read(bought("7.00"))).toBeNull();
    expect(read(bought("4.99", { flags: ["total_missing"] }))).toBeNull();
  });

  it("needs nothing when the lines already match", () => {
    expect(read(bought("4.99"))).toMatch(/already come to the receipt's total without it/);
  });

  it("settles one of two rows alike for each answer", () => {
    const row = "FERNLEAF BASIL 0.89";
    const p = bought("7.00", {
      printed_checks: { unread_rows: [row, row], rows_not_needed: [row] },
    });
    expect(unreadRows(p, p.lines).map((r) => r.state)).toEqual(["not_needed", "open"]);
  });
});

describe("the printed item count", () => {
  const count = (item_count: number, line: object = {}) => {
    const p = bought("4.99", {
      lines: [{ ...aliasLine, ...line }],
      printed_checks: { item_count },
    });
    return checks(p).find((c) => c.key === "items");
  };

  it("counts two of one item on one line as two", () => {
    expect(count(2, { qty: "2" })).toMatchObject({ ok: true, read: "2" });
    expect(count(3, { qty: "2" })).toMatchObject({ ok: false, read: "2" });
  });

  it("counts a weight as one, and takes a till that counts lines", () => {
    expect(count(1, { qty: "1.3", unit: "lb" })?.ok).toBe(true);
    expect(count(1, { qty: "2" })?.ok).toBe(true);
  });
});

it("does not call a stand-in total a match", () => {
  expect(linesMatch(bought("4.99"))).toBe(true);
  expect(linesMatch(bought("4.99", { flags: ["total_missing"] }))).toBe(false);
});

it("asks about a savings total read as a line only while the lines don't match", () => {
  const line = { ...aliasLine, line_kind: "discount" as const, flags: ["savings_summary"] };
  expect([needsYou(line, false), needsYou(line, true)]).toEqual([true, false]);
});
