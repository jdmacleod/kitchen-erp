// The sentences on the price changes page (20, 2Y-1). Amounts are decimal strings;
// nothing here goes through a float.

import type { ChangeGroup, PriceChanges, RepeatPurchase } from "../api/priceChanges";
import { cmp, formatMoney, isZero, mul, roundTo, sub } from "./decimal";

export const groupLabel: Record<ChangeGroup, string> = {
  more: "Cost more",
  same: "About the same",
  less: "Cost less",
  check: "To check",
  not_compared: "Couldn't be compared",
};

export const unsigned = (a: string) => a.replace("-", "");
const isMore = (a: string) => cmp(a, "0") > 0;

/** How many repeat purchases the totals rest on. */
export function countedPurchases(counts: PriceChanges["counts"]): number {
  return counts.more + counts.same + counts.less;
}

/** Everything bought again, whether or not it could be counted. */
export function boughtAgain(counts: PriceChanges["counts"]): number {
  return countedPurchases(counts) + counts.check + counts.not_compared + counts.too_old;
}

/** "+$0.40", "-$0.75" or "$0.00": the sign says which way, never a colour. */
export function signedMoney(effect: string): string {
  const cents = roundTo(effect, 2);
  if (isZero(cents)) return formatMoney("0");
  return isMore(cents) ? `+${formatMoney(cents)}` : formatMoney(cents);
}

/** Whole dollars from $10 up, where the cents say nothing. */
export function places(total: string): number {
  return cmp(unsigned(total), "10") >= 0 ? 0 : 2;
}

/** "You paid $21 more than at last time's prices (+1.9%)." */
export function totalSentence(total: NonNullable<PriceChanges["total"]>): string {
  const effect = roundTo(total.effect, places(total.effect));
  if (isZero(effect)) return "You paid the same as at last time's prices.";
  const amount = formatMoney(unsigned(effect), places(total.effect));
  const percent = total.percent === null ? null : roundTo(total.percent, 1);
  const share = percent === null ? "" : ` (${isMore(percent) ? "+" : ""}${percent}%)`;
  return `You paid ${amount} ${isMore(effect) ? "more" : "less"} than at last time's prices${share}.`;
}

/**
 * "$18 of that at the same store, $3 from buying somewhere else.", or null when nothing
 * was bought at another store. The two always add up to the total as it is shown, so
 * the same store's part is what remains of it. Parts that pull in opposite directions
 * each say which way.
 */
export function storeSentence(body: PriceChanges): string | null {
  const other = body.by_store.other_store;
  if (!body.total || other.effect === null || other.more + other.same + other.less === 0) {
    return null;
  }
  const to = places(body.total.effect);
  const total = roundTo(body.total.effect, to);
  const elsewhere = roundTo(other.effect, to);
  const here = sub(total, elsewhere);
  const money = (a: string) => formatMoney(unsigned(a), to, to);
  const opposed = cmp(mul(here, elsewhere), "0") < 0 || isZero(total);
  if (!opposed)
    return `${money(here)} of that at the same store, ${money(elsewhere)} from buying somewhere else.`;
  const way = (a: string) =>
    isZero(a) ? "the same" : `${money(a)} ${isMore(a) ? "more" : "less"}`;
  return `${capital(way(here))} at the same store, ${way(elsewhere)} from buying somewhere else.`;
}

const capital = (s: string) => s[0].toUpperCase() + s.slice(1);

/** "Covers 62% of grocery spending in this period. Left out: 4 that couldn't be compared." */
export function footnote({ coverage, counts }: PriceChanges): string {
  const left = [
    counts.not_compared > 0 ? `${counts.not_compared} that couldn't be compared` : "",
    counts.too_old > 0 ? `${counts.too_old} last bought over two years ago` : "",
    counts.alcohol > 0 ? `${counts.alcohol} alcohol` : "",
  ].filter(Boolean);
  const covers =
    coverage === null
      ? ""
      : `Covers ${roundTo(mul(coverage, "100"), 0)}% of grocery spending in this period.`;
  return [covers, left.length > 0 ? `Left out: ${left.join(", ")}.` : ""].filter(Boolean).join(" ");
}

/** What happened to one product's price, in a word: "cost more", "to check". */
export function changeWord(r: Pick<RepeatPurchase, "group">): string {
  return groupLabel[r.group].toLowerCase();
}
