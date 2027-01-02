// Price changes since last time (20, 2Y-1): what was bought again, and for how much.
// Every figure is worked out by the server; the page only words it.

import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { qs, type Page } from "./catalog";
import { api } from "./client";

export type ChangeGroup = "more" | "same" | "less" | "check" | "not_compared";
export type StoreChoice = "same" | "other";

export interface ChangeSide {
  purchase_id: string;
  purchased_at: string;
  store_name: string;
  paid: string;
  qty: string | null;
  unit: string | null;
  unit_price: string | null;
  display_unit: string | null;
}

export interface RepeatPurchase {
  id: string;
  product: {
    id: string;
    name: string;
    brand: string | null;
    ingredient_id: string;
    ingredient_name: string;
  };
  group: ChangeGroup;
  now: ChangeSide;
  last: ChangeSide;
  effect: string | null;
  ratio: string | null;
  same_store: boolean;
  sale_now: boolean;
  sale_then: boolean;
}

export interface StoreChanges {
  more: number;
  same: number;
  less: number;
  effect: string | null;
}

/** One area's "food at home" CPI as BLS published it, and the yardstick from it (2Y-2). */
export interface CpiArea {
  /** "the Los Angeles area", "the US". */
  name: string;
  national: boolean;
  /** The first day of the newest month published. */
  month: string;
  /** Percent over 12 months; null when `compared_month` has no figure. */
  year_change: string | null;
  compared_month: string;
  /** Null whenever `total` is, or when a month it needs has no figure. */
  yardstick: string | null;
  retrieved_at: string;
}

export interface PriceChanges {
  period: { from: string; to: string };
  counts: Record<ChangeGroup | "too_old" | "alcohol", number>;
  /** Null with fewer than `min_for_totals` counted purchases. */
  total: { effect: string; cost_last_time: string; percent: string | null } | null;
  min_for_totals: number;
  by_store: { same_store: StoreChanges; other_store: StoreChanges };
  coverage: string | null;
  movers: RepeatPurchase[];
  /** The household's own area first; null when the CPI is off, empty before a first fetch. */
  cpi: CpiArea[] | null;
}

export interface ChangeFilters {
  group?: ChangeGroup;
  store?: StoreChoice;
}

export interface ChangeQuarter {
  /** The quarter's first and last day, as calendar dates. */
  from: string;
  to: string;
  more: number;
  same: number;
  less: number;
}

export interface PriceChangeTrend {
  /** Oldest first; the last one is the quarter still running. */
  quarters: ChangeQuarter[];
  min_for_bar: number;
}

/** What rose most last week, for the weekly summary (22, UI-11). */
export interface LastWeek {
  /** The Monday it started on. */
  week: string;
  rise: RepeatPurchase | null;
}

const keys = {
  lastWeek: ["price-changes", "last-week"] as const,
  trend: ["price-changes", "trend"] as const,
  summary: ["price-changes", "summary"] as const,
  items: (filters: ChangeFilters) => ["price-changes", "items", filters] as const,
};

export function usePriceChanges() {
  return useQuery({
    queryKey: keys.summary,
    queryFn: () => api<PriceChanges>("/price-changes"),
  });
}

export function useLastWeek() {
  return useQuery({
    queryKey: keys.lastWeek,
    queryFn: () => api<LastWeek>("/price-changes/last-week"),
  });
}

export function usePriceChangeTrend() {
  return useQuery({
    queryKey: keys.trend,
    queryFn: () => api<PriceChangeTrend>("/price-changes/trend"),
  });
}

export function usePriceChangeItems(filters: ChangeFilters, enabled = true) {
  return useInfiniteQuery({
    queryKey: keys.items(filters),
    queryFn: ({ pageParam }) =>
      api<Page<RepeatPurchase>>(
        `/price-changes/items${qs({ group: filters.group, store: filters.store, cursor: pageParam })}`,
      ),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    enabled,
  });
}
