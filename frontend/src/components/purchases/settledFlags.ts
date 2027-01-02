// Which of a line's flags still ask something, for the "Needs you" filter and the tags.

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
  "savings_summary",
  "saving_amount_from_row",
  "qty_from_line_above",
  "qty_from_line_below",
];

/** Whether a flag only says what was done: always, or because the lines ``matched`` the total. */
export function asksNothing(flag: string, matched: boolean): boolean {
  return QUIET_FLAGS.includes(flag) || (matched && SETTLED_BY_TOTAL.includes(flag));
}
