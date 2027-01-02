import { isQuietLine, type Purchase, type PurchaseLine } from "../../api/purchases";
import { isSetAside } from "../../api/supplies";
import { linesMatch } from "../../lib/reconcile";
import { orphanSaving } from "./lineParts";

// What on a draft still needs a person, and when nothing does (issue 676).

/** Flags that say what was done, not that anything needs a person (2S, U8). */
const QUIET_FLAGS = ["parent_inferred", "saving_in_price", "left_waiting"];

/**
 * Questions about amounts that the receipt's total answers once the lines come to
 * it: whether a saving is in the price, and which item a weight belongs to (issue 676).
 */
const SETTLED_BY_TOTAL = [
  "saving_in_price_by_total",
  "saving_in_price_by_habit",
  "saving_already_netted",
  "saving_amount_from_row",
  "qty_from_line_above",
  "qty_from_line_below",
];

/**
 * A line that needs a person: flagged, or an item with no product or with
 * suggestions to weigh. Not ignored lines, and not ones matched automatically.
 * With the lines ``matched`` to the total, flags that total settles ask nothing.
 */
export function needsYou(line: PurchaseLine, matched = false): boolean {
  if (isQuietLine(line)) return false;
  const isItem = line.line_kind === "item";
  return (
    line.flags.some(
      (f) => !QUIET_FLAGS.includes(f) && !(matched && SETTLED_BY_TOTAL.includes(f)),
    ) ||
    orphanSaving(line) ||
    (isItem && !isSetAside(line) && (!line.product || (line.suggestions?.length ?? 0) > 0))
  );
}

/** What a reading flags that the lines alone don't show, each asking for a look. */
const ASKS_FIRST = [
  "reconcile_mismatch",
  "total_mismatch",
  "lines_partial",
  "purchased_at_missing",
];

/** A receipt with nothing left to settle but its lines, which the caller checks. */
export function readyToCommit(purchase: Purchase): boolean {
  return (
    purchase.status === "draft" &&
    purchase.receipt_document_id !== null &&
    purchase.vendor_location !== null &&
    purchase.lines.length > 0 &&
    purchase.held !== true &&
    !purchase.flags.some((f) => ASKS_FIRST.includes(f)) &&
    linesMatch(purchase)
  );
}
