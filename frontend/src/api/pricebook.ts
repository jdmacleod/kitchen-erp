// Phase 2E wire types and hooks: price history, offers, the comparison matrix,
// the map's cheapest layer, the location price panel, and the needs-a-bridge
// list. Prices are strings; they are turned into numbers only for chart geometry.

import { useQuery } from "@tanstack/react-query";
import { qs, type CanonicalUnit } from "./catalog";
import { api } from "./client";
import type { PriceScope, VendorKind } from "./geo";
import type { NormStatus, ObservationSource } from "./purchases";

// --- types ------------------------------------------------------------------

/**
 * The regular price beside what was paid (issue 381): set only when the receipt's
 * row proves a saving already in the price. `price` and every unit price stay what
 * was paid, and cheapest reads those. The display figure is in the row's
 * `display_unit`.
 */
export interface RegularPrice {
  regular_price?: string | null;
  regular_display_unit_price?: string | null;
}

export interface PricePoint extends RegularPrice {
  observation_id: string;
  observed_at: string;
  price: string;
  qty: string;
  unit: string;
  is_promo: boolean;
  source: ObservationSource;
  norm_unit_price: string | null;
  norm_unit: string | null;
  /** As shown: per lb, oz or fl oz (or kg, L), worked out by the server (issue 245). */
  display_unit_price: string | null;
  display_unit: string | null;
  norm_status: NormStatus | null;
  location_id: string;
  location_name: string;
  vendor_id: string;
  vendor_name: string;
  price_scope: PriceScope;
  /** Vendor id for chain-scoped vendors, location id otherwise. */
  series: string;
}

export interface LatestPrice extends RegularPrice {
  location_id: string;
  location_name: string;
  vendor_id: string;
  vendor_name: string;
  price_scope: PriceScope;
  observation_id: string;
  observed_at: string;
  price: string;
  qty: string;
  unit: string;
  is_promo: boolean;
  norm_unit_price: string | null;
  norm_unit: string | null;
  /** As shown: per lb, oz or fl oz (or kg, L), worked out by the server (issue 245). */
  display_unit_price: string | null;
  display_unit: string | null;
  norm_status: NormStatus | null;
  /** Whole days as a decimal string (the API serializes every number this way). */
  age_days: string | number;
  stale: boolean;
}

export interface ProductPrices {
  points: PricePoint[];
  latest: LatestPrice[];
}

/** Days before a price counts as stale, keyed by perishability. */
export interface Offer extends RegularPrice {
  product_id: string;
  product_name: string;
  brand: string | null;
  /** A store's own brand (2R-3): its tier and family; false for national or unknown. */
  is_store_brand?: boolean;
  /** Marked organic on the product (produce). */
  organic?: boolean;
  brand_tier?: string | null;
  brand_family_name?: string | null;
  quality_rating: number | null;
  pack_qty: string | null;
  pack_unit: string | null;
  location_id: string;
  location_name: string;
  vendor_id: string;
  vendor_name: string;
  price_scope: PriceScope;
  observation_id: string;
  observed_at: string;
  price: string;
  qty: string;
  unit: string;
  is_promo: boolean;
  norm_unit_price: string | null;
  norm_unit: string | null;
  /** As shown: per lb, oz or fl oz (or kg, L), worked out by the server (issue 245). */
  display_unit_price: string | null;
  display_unit: string | null;
  norm_status: NormStatus | null;
  /** Whole days as a decimal string (the API serializes every number this way). */
  age_days: string | number;
  stale: boolean;
}

export interface OfferList {
  items: Offer[];
  stale_after_days: number;
}

export interface CompareCell extends RegularPrice {
  product_id: string;
  /** The kind of the row's ingredient the product is of, when it isn't of it (issue 525). */
  kind_name?: string | null;
  product_name: string;
  brand: string | null;
  /** A store's own brand (2R-3): its tier and family; false for national or unknown. */
  is_store_brand?: boolean;
  /** Marked organic on the product (produce). */
  organic?: boolean;
  brand_tier?: string | null;
  brand_family_name?: string | null;
  quality_rating: number | null;
  location_id: string;
  location_name: string;
  observation_id: string;
  observed_at: string;
  is_promo: boolean;
  norm_unit_price: string;
  norm_unit: string;
  /** As shown: per lb, oz or fl oz (or kg, L), worked out by the server (issue 245). */
  display_unit_price: string | null;
  display_unit: string | null;
  stale: boolean;
  cheapest: boolean;
  age_days?: string | number;
}

export interface CompareRow {
  ingredient_id: string;
  ingredient_name: string;
  canonical_unit: CanonicalUnit;
  /** A missing vendor key means nothing is known: render blank, never zero. */
  cells: Record<string, CompareCell>;
}

export interface CompareResult {
  vendors: { id: string; name: string }[];
  rows: CompareRow[];
  stale_after_days: number;
}

export interface PricePanel {
  last_visit: string | null;
  spend: string | null;
  /** The part of spend that went on kitchen supplies (spec 04, 2T). */
  supply_spend?: string | null;
  visits: number;
  period_days: number;
  recent: {
    observation_id: string;
    observed_at: string;
    price: string;
    qty: string;
    unit: string;
    is_promo: boolean;
    norm_unit_price: string | null;
    norm_unit: string | null;
    /** As shown: per lb, oz or fl oz (or kg, L), worked out by the server (issue 245). */
    display_unit_price: string | null;
    display_unit: string | null;
    norm_status: NormStatus | null;
    product_id: string;
    product_name: string;
    brand: string | null;
  }[];
}

export interface CheapestItem {
  location_id: string;
  location_name: string;
  lat: string;
  lon: string;
  vendor_id: string;
  vendor_name: string;
  kind: VendorKind;
  product_id: string;
  product_name: string;
  quality_rating: number | null;
  observation_id: string;
  observed_at: string;
  is_promo: boolean;
  norm_unit_price: string;
  norm_unit: string;
  /** As shown: per lb, oz or fl oz (or kg, L), worked out by the server (issue 245). */
  display_unit_price: string | null;
  display_unit: string | null;
  stale: boolean;
}

export interface CheapestResult {
  items: CheapestItem[];
  unit: string | null;
  display_unit: string | null;
}

export interface NeedsBridgeItem {
  ingredient: { id: string; name: string; canonical_unit: CanonicalUnit };
  product: {
    id: string;
    name: string;
    brand: string | null;
    pack_qty: string | null;
    pack_unit: string | null;
  };
  status: NormStatus;
  /** No density, but every product of this g ingredient is sold by volume (issue 358). */
  switch_to_ml?: boolean;
  /** A standard entry in another unit (issue 527): Tidy the catalog's switch, or made here once skipped there. */
  standard_switch?: { unit: string; key: string; skipped: boolean } | null;
  observation_count: number;
  /** Every current price of the product; the rest already compare. */
  price_count?: number;
  latest_observed_at: string;
  /** Recipes its ingredient is in, and days it was bought on in the last year (issue 592). */
  recipe_count?: number;
  bought_days?: number;
  /** Home counts these; the page lists the rest after them, under Others. */
  worth_doing?: boolean;
}

/** Why a bridge is worth doing: "in 4 recipes · bought on 6 days in the last year". */
export function bridgeUse(item: NeedsBridgeItem): string | null {
  const recipes = item.recipe_count ?? 0;
  const days = item.bought_days ?? 0;
  const said = [
    recipes > 0 ? `in ${recipes} ${recipes === 1 ? "recipe" : "recipes"}` : null,
    days > 0 ? `bought on ${days} ${days === 1 ? "day" : "days"} in the last year` : null,
  ].filter(Boolean);
  return said.length > 0 ? said.join(" · ") : null;
}

/** Which brands an offer list keeps (2R-3). */
export type BrandScope = "all" | "store" | "national";
/** Which produce an offer list keeps: all, organic only, or conventional only. */
export type OrganicScope = "all" | "organic" | "conventional";

export interface PriceFilters {
  min_quality?: number | "";
  exclude_stale?: boolean;
  exclude_promo?: boolean;
  /** Offers and compare only; the cheapest-price read ignores it. */
  brand_scope?: BrandScope;
  /** Offers and compare only, like `brand_scope`. */
  organic_scope?: OrganicScope;
}

export interface CompareInput extends PriceFilters {
  ingredient_ids: string[];
  /** Only prices at this kitchen's locations (17, 4A; UI-8.8); unset, every kitchen's. */
  home_base_id?: string;
}

// --- keys and hooks ---------------------------------------------------------

const enc = encodeURIComponent;

export const priceKeys = {
  productPrices: (id: string) => ["price-book", "product", id] as const,
  offers: (id: string, f: PriceFilters) => ["price-book", "offers", id, f] as const,
  compare: (input: CompareInput) => ["price-book", "compare", input] as const,
  panel: (id: string, days: number) => ["price-book", "panel", id, days] as const,
  cheapest: (ingredientId: string, f: PriceFilters) =>
    ["price-book", "cheapest", ingredientId, f] as const,
  needsBridge: ["price-book", "needs-bridge"] as const,
};

export function useProductPrices(productId: string | undefined) {
  return useQuery({
    queryKey: priceKeys.productPrices(productId ?? ""),
    queryFn: () => api<ProductPrices>(`/products/${enc(productId ?? "")}/prices`),
    enabled: Boolean(productId),
  });
}

export function useIngredientOffers(ingredientId: string | undefined, filters: PriceFilters) {
  return useQuery({
    queryKey: priceKeys.offers(ingredientId ?? "", filters),
    queryFn: () =>
      api<OfferList>(
        `/ingredients/${enc(ingredientId ?? "")}/offers${qs({
          min_quality: filters.min_quality,
          exclude_stale: filters.exclude_stale,
          exclude_promo: filters.exclude_promo,
          brand_scope:
            filters.brand_scope && filters.brand_scope !== "all" ? filters.brand_scope : undefined,
          organic_scope:
            filters.organic_scope && filters.organic_scope !== "all"
              ? filters.organic_scope
              : undefined,
        })}`,
      ),
    enabled: Boolean(ingredientId),
    placeholderData: (previous) => previous,
  });
}

/** One day's cheapest normalized price, for the hub's sparkline (D22). */
export interface IngredientPricePoint extends RegularPrice {
  observation_id: string;
  observed_at: string;
  norm_unit_price: string;
  norm_unit: string;
  /** As shown: per lb, oz or fl oz (or kg, L), worked out by the server (issue 245). */
  display_unit_price: string | null;
  display_unit: string | null;
  is_promo: boolean;
  source: string;
  product_id: string;
  product_name: string;
  location_id: string;
  vendor_id: string;
  vendor_name: string;
}

export interface IngredientPriceHistory {
  days: number;
  /** Oldest first, one per day. */
  points: IngredientPricePoint[];
  /** The range over every price in the window; null when there are none. */
  low: string | null;
  high: string | null;
  display_low: string | null;
  display_high: string | null;
  display_unit: string | null;
}

export function useIngredientPriceHistory(ingredientId: string | undefined, days = 90) {
  return useQuery({
    queryKey: ["price-history", ingredientId ?? "", days] as const,
    queryFn: () =>
      api<IngredientPriceHistory>(
        `/ingredients/${enc(ingredientId ?? "")}/price-history${qs({ days })}`,
      ),
    enabled: Boolean(ingredientId),
  });
}

/** A read that happens to be a POST: the ingredient set is the query key. */
export function useCompare(input: CompareInput) {
  return useQuery({
    queryKey: priceKeys.compare(input),
    queryFn: () => {
      const body: Record<string, unknown> = { ingredient_ids: input.ingredient_ids };
      if (input.min_quality) body.min_quality = input.min_quality;
      if (input.exclude_stale) body.exclude_stale = true;
      if (input.exclude_promo) body.exclude_promo = true;
      if (input.brand_scope && input.brand_scope !== "all") body.brand_scope = input.brand_scope;
      if (input.organic_scope && input.organic_scope !== "all")
        body.organic_scope = input.organic_scope;
      if (input.home_base_id) body.home_base_id = input.home_base_id;
      return api<CompareResult>("/price-book/compare", { method: "POST", body });
    },
    enabled: input.ingredient_ids.length > 0,
    placeholderData: (previous) => previous,
  });
}

export function useLocationPricePanel(locationId: string | undefined, days: number) {
  return useQuery({
    queryKey: priceKeys.panel(locationId ?? "", days),
    queryFn: () =>
      api<PricePanel>(`/vendor-locations/${enc(locationId ?? "")}/price-panel${qs({ days })}`),
    enabled: Boolean(locationId),
    placeholderData: (previous) => previous,
  });
}

export function useCheapest(ingredientId: string | undefined, filters: PriceFilters) {
  return useQuery({
    queryKey: priceKeys.cheapest(ingredientId ?? "", filters),
    queryFn: () =>
      api<CheapestResult>(
        `/price-book/cheapest${qs({ ingredient_id: ingredientId, min_quality: filters.min_quality, exclude_stale: filters.exclude_stale })}`,
      ),
    enabled: Boolean(ingredientId),
    placeholderData: (previous) => previous,
  });
}

export function useNeedsBridge() {
  return useQuery({
    queryKey: priceKeys.needsBridge,
    queryFn: () => api<{ items: NeedsBridgeItem[] }>("/price-book/needs-bridge"),
    select: (data) => data.items,
  });
}

// --- formatting -------------------------------------------------------------

/** "today", "1 day", "12 days"; from age_days when given, else from the timestamp. */
export function formatAge(
  ageDays: string | number | null | undefined,
  observedAt?: string,
): string {
  // Age is a whole number of days for display only, never money; Number() is safe here.
  let days: number | null =
    ageDays === null || ageDays === undefined || ageDays === ""
      ? null
      : Math.floor(Number(ageDays));
  if (days !== null && !Number.isFinite(days)) days = null;
  if (days === null && observedAt) {
    const then = new Date(observedAt).getTime();
    if (!Number.isNaN(then)) days = Math.max(0, Math.floor((Date.now() - then) / 86_400_000));
  }
  if (days === null) return "";
  if (days === 0) return "today";
  return days === 1 ? "1 day" : `${days} days`;
}

/** Where a failed normalization is fixed: the ingredient's bridge editor or the product's pack. */
export function bridgeFixLink(
  status: NormStatus,
  ingredientId: string,
  productId: string,
): { to: string; text: string } {
  switch (status) {
    case "no_density":
      return {
        to: `/catalog/ingredients/${enc(ingredientId)}#density-heading`,
        text: "Add a density",
      };
    case "unknown_measure":
      return {
        to: `/catalog/ingredients/${enc(ingredientId)}#measures-heading`,
        text: "Add the measure",
      };
    case "no_pack":
      return { to: `/catalog/products/${enc(productId)}`, text: "Set the pack" };
    case "no_bunch_weight":
      return { to: "/catalog/bridges#products", text: "Weigh one bunch" };
    default:
      return { to: `/catalog/products/${enc(productId)}`, text: "Check the product" };
  }
}

export const normStatusText: Record<NormStatus, string> = {
  ok: "normalized",
  no_density: "no density",
  unknown_measure: "unknown measure",
  no_pack: "no pack size",
  no_qty: "no quantity",
  no_bunch_weight: "bunch not weighed",
};
