import type { LineAddInput, Purchase, PurchaseLine } from "../api/purchases";
import { add, cmp, formatMoney, roundTo, sub } from "./decimal";
import { breakdown, linesMatch } from "./reconcile";

// What a row the reader did not read as a line probably is, and what adding it
// would do (issue 676). Pure: the review page renders what this finds.

/**
 * The last amount a row prints ("FERNLEAF BASIL $0.89" gives 0.89, "1,234.56"
 * gives 1234.56), unless it is negative ("-2.50" or "2.50-").
 */
export function rowAmount(row: string): string | null {
  const amounts = [
    ...row.matchAll(/(-?)\$?(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d+)[.,](\d{2})(?![\d,])(-?)/g),
  ];
  const last = amounts.at(-1);
  if (!last || last[1] === "-" || last[4] === "-") return null;
  return `${last[2].replaceAll(",", "")}.${last[3]}`;
}

export interface UnreadRow {
  row: string;
  amount: string | null;
  state: "open" | "added" | "not_needed";
}

/** The rows not read, each with what a person has done about it. */
export function unreadRows(purchase: Purchase, lines: PurchaseLine[]): UnreadRow[] {
  const printed = purchase.printed_checks;
  // Each saved line answers one unread row, so a row printed twice and added once
  // still offers the second. The lines a repeated row was already read into answer none.
  const saved = new Map<string | null, number>();
  for (const line of lines) saved.set(line.raw_text, (saved.get(line.raw_text) ?? 0) + 1);
  for (const [row, read] of Object.entries(printed?.repeats_read ?? {}))
    saved.set(row, (saved.get(row) ?? 0) - read);
  const notNeeded = new Map<string, number>();
  for (const row of printed?.rows_not_needed ?? [])
    notNeeded.set(row, (notNeeded.get(row) ?? 0) + 1);
  const take = <K>(left: Map<K, number>, key: K) => {
    const n = left.get(key) ?? 0;
    if (n > 0) left.set(key, n - 1);
    return n > 0;
  };
  return (printed?.unread_rows ?? []).map((row) => ({
    row,
    amount: rowAmount(row),
    state: take(saved, row) ? "added" : take(notNeeded, row) ? "not_needed" : "open",
  }));
}

export interface RowReading {
  words: string;
  /** What a row that needs nothing added is; absent when adding it closes the gap. */
  settled?: "saving" | "spare";
}

/** What the receipt's own figures say about one open row, or null when they don't. */
export function rowReading(
  purchase: Purchase,
  rows: UnreadRow[],
  row: UnreadRow,
): RowReading | null {
  if (row.amount === null) return null;
  const { gap, savings, inPrice } = breakdown(purchase);
  if (linesMatch(purchase)) {
    const printed = purchase.printed_checks?.savings_total;
    const missing = printed ? roundTo(sub(printed, add(savings, inPrice)), 2) : null;
    const open = rows.filter((r) => r.state === "open" && r.amount !== null);
    const all = open.reduce((total, r) => add(total, r.amount ?? "0"), "0");
    const isSaving =
      missing !== null && (cmp(missing, row.amount) === 0 || cmp(missing, all) === 0);
    return isSaving
      ? {
          words: `This looks like a ${formatMoney(row.amount)} saving already in the price. Nothing to add.`,
          settled: "saving",
        }
      : {
          words: "The lines already come to the receipt's total without it. Nothing to add.",
          settled: "spare",
        };
  }
  if (gap === null || purchase.flags.includes("total_missing")) return null;
  if (cmp(add(gap, row.amount), "0") === 0)
    return { words: "Adding it as a purchase makes the lines match the receipt's total." };
  if (cmp(gap, row.amount) === 0)
    return { words: "Adding it as a saving makes the lines match the receipt's total." };
  return null;
}

/** One line for rows that all need nothing, or null while any still does (issue 700). */
export function settledRowsWords(purchase: Purchase, rows: UnreadRow[]): string | null {
  const open = rows.filter((r) => r.state === "open");
  const kinds = open.map((r) => rowReading(purchase, rows, r)?.settled);
  if (rows.length === 0 || kinds.includes(undefined)) return null;
  const n = open.length;
  if (n === 0) return "Every printed row is accounted for.";
  const what = n === 1 ? "1 printed row not added" : `${n} printed rows not added`;
  if (kinds.includes("spare"))
    return `${what}: the total matches without ${n === 1 ? "it" : "them"}.`;
  return `${what}: ${n === 1 ? "a saving already in the price" : "savings already in the prices"}.`;
}

export interface RowChoice {
  kind: "purchase" | "saving" | "saving_in_price";
  input: LineAddInput;
  /** What the lines would then come to, in words. */
  effect: string;
}

function comesTo(purchase: Purchase, change: string): string {
  const { linesTotal, total } = breakdown(purchase);
  const after = roundTo(add(linesTotal, change), 2);
  if (total === null || purchase.flags.includes("total_missing"))
    return `the lines come to ${formatMoney(after)}`;
  const off = roundTo(sub(after, total), 2);
  if (cmp(off, "0") === 0) return `the lines come to ${formatMoney(after)}, the receipt's total`;
  const short = cmp(off, "0") < 0;
  const by = formatMoney(short ? sub("0", off) : off);
  return `the lines come to ${formatMoney(after)}, ${by} ${short ? "short of" : "over"} the total`;
}

/**
 * The ways to add a row. A saving comes off the total, or is one the prices already
 * have and is kept for the record. Lines that match can only hold the second, and
 * lines over the total only need the first; short lines may hide either.
 */
export function rowChoices(purchase: Purchase, row: UnreadRow): RowChoice[] {
  if (row.amount === null) return [];
  const { gap } = breakdown(purchase);
  const saving: LineAddInput = {
    raw_text: row.row,
    line_kind: "discount",
    line_total: row.amount,
  };
  const choices: RowChoice[] = [
    {
      kind: "purchase",
      input: { raw_text: row.row, line_kind: "item", line_total: row.amount },
      effect: `As a purchase, ${comesTo(purchase, row.amount)}.`,
    },
  ];
  if (!linesMatch(purchase))
    choices.push({
      kind: "saving",
      input: saving,
      effect: `As a saving, ${comesTo(purchase, sub("0", row.amount))}.`,
    });
  if (gap === null || cmp(gap, "0.02") <= 0)
    choices.push({
      kind: "saving_in_price",
      input: { ...saving, in_price: true },
      effect: "As a saving already in the price, the lines don't change.",
    });
  return choices;
}
