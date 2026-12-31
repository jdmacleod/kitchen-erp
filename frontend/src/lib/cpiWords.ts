// The sentences for the CPI beside the price changes (20, 2Y-2). It describes prices in
// an area and is never a verdict on the household's own. Amounts are decimal strings.

import type { CpiArea } from "../api/priceChanges";
import { cmp, formatMoney, isZero, roundTo } from "./decimal";
import { formatDate } from "./format";
import { places, unsigned } from "./priceChangeWords";

const MONTHS =
  "January February March April May June July August September October November December".split(
    " ",
  );

/** "2026-11-01" as "November 2026": a calendar month, never shifted by zone. */
export function monthName(ymd: string): string {
  const [year, month] = ymd.split("-");
  return `${MONTHS[Number(month) - 1]} ${year}`;
}

/**
 * "If each item had followed the CPI since you last bought it, you'd have paid $26 more in
 * the Los Angeles area, or $19 more at the US average.", or null without a yardstick.
 */
export function yardstickSentence(areas: CpiArea[]): string | null {
  const parts = areas.flatMap((a) => {
    if (a.yardstick === null) return [];
    const to = places(a.yardstick);
    const amount = roundTo(a.yardstick, to);
    const paid = isZero(amount)
      ? "the same"
      : `${formatMoney(unsigned(amount), to)} ${cmp(amount, "0") > 0 ? "more" : "less"}`;
    return [`${paid} ${a.national ? "at the US average" : `in ${a.name}`}`];
  });
  if (parts.length === 0) return null;
  return `If each item had followed the CPI since you last bought it, you'd have paid ${parts.join(", or ")}.`;
}

/** Why an area's yardstick is missing, for the areas where the total beside it isn't. */
export function hiddenYardsticks(areas: CpiArea[]): string | null {
  const names = areas.filter((a) => a.yardstick === null).map((a) => a.name);
  if (names.length === 0) return null;
  return `The CPI figures for ${names.join(" and ")} are out of date or don't go back far enough to compare with your purchases.`;
}

/**
 * "retrieved Dec 11, 2026", or each area's own day when they differ: changing the area and
 * back leaves one area's figures older than the other's.
 */
export function retrievedWords(areas: CpiArea[]): string {
  const days = [...new Set(areas.map((a) => formatDate(a.retrieved_at)))];
  if (days.length === 1) return `retrieved ${days[0]}`;
  return `retrieved ${areas.map((a) => `${formatDate(a.retrieved_at)} for ${a.name}`).join(" and ")}`;
}

const changeWords = (percent: string) =>
  isZero(percent) ? "unchanged" : `${cmp(percent, "0") > 0 ? "up" : "down"} ${unsigned(percent)}%`;

/**
 * The published figures: "Food at home, November 2026: up 4.5% in a year in the Los
 * Angeles area, up 3.1% in the US." One sentence for each month, as areas can differ.
 */
export function publishedSentences(areas: CpiArea[]): string[] {
  const out: string[] = [];
  const known = areas.filter((a) => a.year_change !== null);
  for (const month of new Set(known.map((a) => a.month))) {
    const parts = known
      .filter((a) => a.month === month)
      .map((a, i) => {
        const change = changeWords(a.year_change ?? "");
        return `${change}${i === 0 ? " in a year" : ""} in ${a.name}`;
      });
    out.push(`Food at home, ${monthName(month)}: ${parts.join(", ")}.`);
  }
  const unknown = areas.filter((a) => a.year_change === null);
  for (const a of unknown) {
    const where = areas.length > 1 ? ` for ${a.name}` : "";
    out.push(
      `BLS published no figure${where} for ${monthName(a.compared_month)}, so there's no 12-month change for ${monthName(a.month)}.`,
    );
  }
  return out;
}
