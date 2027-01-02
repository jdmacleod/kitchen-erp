import { isQuietLine, type Purchase, type PurchaseLine } from "../../api/purchases";
import { isSetAside } from "../../api/supplies";
import { linesMatch } from "../../lib/reconcile";
import { orphanSaving } from "./lineParts";
import { asksNothing } from "./settledFlags";

// What on a draft still needs a person, and when nothing does (issue 676).

/**
 * A line that needs a person: flagged, or an item with no product or with
 * suggestions to weigh. Not ignored lines, and not ones matched automatically.
 * With the lines ``matched`` to the total, flags that total settles ask nothing.
 */
export function needsYou(line: PurchaseLine, matched = false): boolean {
  if (isQuietLine(line)) return false;
  const isItem = line.line_kind === "item";
  return (
    line.flags.some((f) => !asksNothing(f, matched)) ||
    orphanSaving(line) ||
    (isItem && !isSetAside(line) && (!line.product || (line.suggestions?.length ?? 0) > 0))
  );
}

/** What a reading flags that the lines alone don't show, each asking for a look. */
const ASKS_FIRST = ["reconcile_mismatch", "total_mismatch", "purchased_at_missing"];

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
