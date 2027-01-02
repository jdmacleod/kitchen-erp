import type { Purchase, PurchaseLine } from "../api/purchases";
import { formatMoney } from "./decimal";
import { breakdown, linesMatch } from "./reconcile";
import { unreadRows } from "./unreadRows";

// What Commit says: the one thing wrong with a draft, if any, and what will
// happen to its prices (issue 700). Pure: the review page renders it.

/** Ids of the panels above the lines, each of which a problem can lead to. */
export const PANEL = {
  whyOff: "review-why-off",
  partial: "review-partial",
  rows: "review-unread-rows",
} as const;

export interface CommitProblem {
  /** What is wrong, in a sentence or two. */
  words: string;
  /** The panel that deals with it, and the button that goes there. */
  goTo: { panel: string; label: string };
}

interface ProblemInput {
  lines: PurchaseLine[];
  /** The lines miss the total, and the page says why. */
  mismatch: boolean;
  /** A part of the receipt was never read. */
  partial: boolean;
  /** The reading flagged rows that no line accounts for. */
  rowsNotRead: boolean;
}

/** How many printed rows still wait for an answer, or null when the reading kept none. */
function openRows(purchase: Purchase, lines: PurchaseLine[]): number | null {
  const rows = unreadRows(purchase, lines);
  return rows.length === 0 ? null : rows.filter((r) => r.state === "open").length;
}

/** What a person should know before committing, or null. Lines at the total have no problem. */
export function commitProblem(purchase: Purchase, input: ProblemInput): CommitProblem | null {
  if (linesMatch(purchase)) return null;
  const words: string[] = [];
  const { gap } = breakdown(purchase);
  if (input.mismatch && gap !== null) {
    const short = gap.startsWith("-");
    words.push(
      `The lines are ${formatMoney(gap.replace("-", ""))} ${short ? "short of" : "over"} the receipt's total.`,
    );
  }
  if (input.partial) {
    words.push("Part of the receipt was not read.");
    return {
      words: words.join(" "),
      goTo: { panel: PANEL.partial, label: "Show the part not read" },
    };
  }
  const open = input.rowsNotRead ? openRows(purchase, input.lines) : 0;
  if (open !== 0) {
    words.push(
      open === null
        ? "Some printed rows were not read as lines."
        : open === 1
          ? "1 printed row was not read as a line."
          : `${open} printed rows were not read as lines.`,
    );
    return { words: words.join(" "), goTo: { panel: PANEL.rows, label: "Show what was not read" } };
  }
  return words.length > 0
    ? { words: words.join(" "), goTo: { panel: PANEL.whyOff, label: "Show why it's off" } }
    : null;
}

export const READY = "Ready to commit.";

/** What a commit does to the price book, and how many lines wait for a product. */
export function commitEffect(purchase: Purchase, prices: number, unresolved: number): string {
  // A recommit keeps the prices of lines that did not change, so it adds no such number.
  const again = purchase.lines.some((l) => l.observation_id);
  const effect = again
    ? "Prices that changed since it was last committed will be updated in your price book."
    : prices === 0
      ? "No prices will be added to your price book yet."
      : `${prices} ${prices === 1 ? "price" : "prices"} will be added to your price book.`;
  const waiting =
    unresolved > 0
      ? ` ${unresolved} ${unresolved === 1 ? "line has no product and waits" : "lines have no product and wait"} in To identify.`
      : "";
  return effect + waiting;
}
