import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { CpiArea, PriceChanges } from "../api/priceChanges";
import { CpiContext } from "../components/pricebook/CpiContext";
import { hiddenYardsticks, publishedSentences, yardstickSentence } from "../lib/cpiWords";

// The CPI beside the price changes (20, 2Y-2; UI-10.3). Invented figures.

const local: CpiArea = {
  name: "the Los Angeles area",
  national: false,
  month: "2026-11-01",
  year_change: "4.5",
  compared_month: "2025-11-01",
  yardstick: "26.3100",
  retrieved_at: "2026-12-11T18:00:00Z",
};
const us: CpiArea = {
  ...local,
  name: "the US",
  national: true,
  year_change: "3.1",
  yardstick: "18.9000",
};

const some = { more: 10, same: 10, less: 10, effect: "21.4000" };
const body = (cpi: PriceChanges["cpi"], enough = true): PriceChanges => ({
  period: { from: "2025-12-31", to: "2026-12-30" },
  counts: { more: 10, same: 10, less: 10, check: 0, not_compared: 0, too_old: 0, alcohol: 0 },
  total: enough ? { effect: "21.4000", cost_last_time: "1126.0000", percent: "1.90" } : null,
  min_for_totals: 30,
  by_store: { same_store: some, other_store: some },
  coverage: "0.6",
  movers: [],
  cpi,
});
const shown = (cpi: PriceChanges["cpi"], enough = true) =>
  render(<CpiContext body={body(cpi, enough)} />);

const YARDSTICK =
  "If each item had followed the CPI since you last bought it, you'd have paid $26 more in the Los Angeles area, or $19 more at the US average.";
const PUBLISHED =
  "Food at home, November 2026: up 4.5% in a year in the Los Angeles area, up 3.1% in the US.";

describe("the CPI beside the price changes", () => {
  it("names each area in words, with the source, the day and the BLS statement", () => {
    shown([local, us]);
    expect(screen.getByText(YARDSTICK)).toBeVisible();
    expect(screen.getByText(PUBLISHED)).toBeVisible();
    const source = screen.getByText(/^Source: US Bureau of Labor Statistics, retrieved /);
    expect(source).toHaveTextContent(/retrieved .*2026/);
    expect(source).toHaveTextContent(
      "BLS.gov cannot vouch for the data or analyses derived from these data after the data have been retrieved from BLS.gov.",
    );
  });

  it("gives each area its own day when they were retrieved on different ones", () => {
    shown([local, { ...us, retrieved_at: "2026-12-20T18:00:00Z" }]);
    expect(
      screen.getByText(/^Source: US Bureau of Labor Statistics, retrieved /),
    ).toHaveTextContent(/retrieved .*11.* for the Los Angeles area and .*20.* for the US\./);
  });

  it("is not there when it is off, and says so before a first fetch", () => {
    const { container, unmount } = shown(null);
    expect(container).toBeEmptyDOMElement();
    unmount();
    shown([]);
    expect(screen.getByText(/haven't been fetched yet/)).toBeVisible();
    expect(screen.queryByText(/^Source/)).toBeNull();
  });

  it("keeps the published figures without a total, and claims nothing is missing", () => {
    shown(
      [local, us].map((a) => ({ ...a, yardstick: null })),
      false,
    );
    expect(screen.getByText(PUBLISHED)).toBeVisible();
    expect(screen.queryByText(/followed the CPI/)).toBeNull();
    expect(screen.queryByText(/out of date/)).toBeNull();
  });

  it("says why one area's yardstick is missing beside a total", () => {
    shown([{ ...local, yardstick: null }, us]);
    expect(screen.getByText(/you'd have paid \$19 more at the US average\.$/)).toBeVisible();
    expect(
      screen.getByText(/^The CPI figures for the Los Angeles area are out of date/),
    ).toBeVisible();
  });
});

describe("the sentences", () => {
  it("say which way, and nothing for a yardstick that isn't there", () => {
    const paid = (yardstick: string) => yardstickSentence([{ ...us, yardstick }]);
    expect(paid("-2.5000")).toMatch(/you'd have paid \$2\.50 less at the US average\.$/);
    expect(paid("0.0020")).toMatch(/you'd have paid the same at the US average\.$/);
    expect(yardstickSentence([{ ...us, yardstick: null }])).toBeNull();
    expect(hiddenYardsticks([us])).toBeNull();
  });

  it("give each month its own sentence, and a month without a year before its reason", () => {
    const october = { ...us, month: "2026-10-01", compared_month: "2025-10-01" };
    expect(publishedSentences([local, { ...october, year_change: "-0.2" }])).toEqual([
      "Food at home, November 2026: up 4.5% in a year in the Los Angeles area.",
      "Food at home, October 2026: down 0.2% in a year in the US.",
    ]);
    expect(publishedSentences([{ ...us, year_change: "0.0" }])).toEqual([
      "Food at home, November 2026: unchanged in a year in the US.",
    ]);
    expect(publishedSentences([{ ...october, year_change: null }])).toEqual([
      "BLS published no figure for October 2025, so there's no 12-month change for October 2026.",
    ]);
  });
});
