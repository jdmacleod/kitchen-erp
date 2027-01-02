// Fixtures for the product review page tests (2L, slice S5). Split out of
// product-review.test.tsx when that file reached the 1200-line limit; the tests
// themselves live in product-review.test.tsx and product-review-later.test.tsx.
import type { ProductPhoto } from "../api/productPhotos";
import type { Proposal } from "../api/proposals";
import { flourProduct, flourProductId, units } from "./catalog-fixtures";
import { adminUser, jsonResponse, type RecordedCall } from "./helpers";

export const proposalId = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9b01";
export const nextId = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9b02";
export const otherProductId = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9b03";
export const code = (digits: string) => digits.replace(/ /g, "");
export const GTIN = code("0 0501 2345 0000 22");
export const OTHER_GTIN = code("0 0501 2345 0000 39");

export function proposal(extra: Partial<Proposal> = {}): Proposal {
  return {
    id: proposalId,
    kind: "new_product",
    status: "pending",
    product_id: null,
    capture: {
      id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9b10",
      channel: "clip",
      source_url: "https://shop.example.test/p/flour",
      captured_at: "2026-09-30T10:00:00Z",
    },
    fields: {
      title: {
        value: "Strong white flour",
        source: "page_data",
        confidence: null,
        alternatives: [{ value: "Flour | Shop", source: "page_meta", confidence: null }],
        conflict: false,
      },
      brand: {
        value: "Larkfield",
        source: "page_data",
        confidence: null,
        alternatives: [],
        conflict: false,
      },
      pack: {
        value: { qty: "1.5", unit: "kg" },
        source: "page_data",
        confidence: null,
        alternatives: [],
        conflict: false,
      },
      gtin: {
        value: GTIN,
        source: "page_data",
        confidence: null,
        alternatives: [],
        conflict: false,
      },
    },
    match: { strong: null, candidates: [], preselect: null },
    listing: {
      vendor_id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9b20",
      canonical_url: "https://shop.example.test/p/flour",
    },
    vendor: {
      id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9b20",
      name: "Juniper Market",
      price_scope: "chain",
      locations: [{ id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9b21", name: "Juniper Market" }],
      suggested_location_id: null,
    },
    price: { amount: "2.10", qty: "1", unit: "each", is_promo: false },
    photos: [],
    jobs: [
      {
        id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9b30",
        kind: "extract",
        status: "done",
        last_error: null,
      },
    ],
    decided_at: null,
    result: null,
    created_at: "2026-09-30T10:00:00Z",
    ...extra,
  };
}

export const strong = (): Proposal =>
  proposal({
    match: {
      strong: { product_id: flourProductId, reason: "identifier" },
      candidates: [],
      preselect: `update:${flourProductId}`,
    },
  });

export function routes(
  p: Proposal,
  extra: Record<string, (c: RecordedCall) => Response> = {},
  pending: string[] = [proposalId],
) {
  return {
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok" }),
    "GET /units": () => jsonResponse(200, { items: units }),
    "GET /inbox": () =>
      jsonResponse(200, {
        items: [],
        reading: { count: 0, photos: 0, pages: 0, oldest_at: null, stalled: false },
      }),
    [`GET /product-proposals/${p.id}`]: () => jsonResponse(200, p),
    [`GET /products/${flourProductId}`]: () => jsonResponse(200, flourProduct),
    [`GET /products/${flourProductId}/photos`]: () =>
      jsonResponse(200, { items: [], primary_image_id: null }),
    [`GET /products/${flourProductId}/prices`]: () => jsonResponse(200, { points: [], latest: [] }),
    "GET /price-observations": () => jsonResponse(200, { items: [], next_cursor: null }),
    "GET /product-proposals": () =>
      jsonResponse(200, {
        items: pending.map((id) => ({
          id,
          kind: "new_product",
          status: "pending",
          title: "Flour",
          brand: null,
          channel: "clip",
          has_conflict: false,
          created_at: "2026-09-30T10:00:00Z",
        })),
        counts: { new_product: pending.length },
      }),
    ...extra,
  };
}

export const media = (n: number) => ({
  small: `/api/v1/media/${n}/160`,
  medium: `/api/v1/media/${n}/480`,
  large: `/api/v1/media/${n}/1200`,
  cutout_medium: null,
  cutout_large: null,
});

export function arrivedPhoto(id: string, size: number): ProductPhoto {
  return {
    id,
    product_id: null,
    width: size,
    height: size,
    has_cutout: false,
    urls: media(size),
    role: "product",
    status: "candidate",
    source_kind: "vendor_listing",
    source_url: null,
    attribution: null,
    cutout_source: null,
    pinned: false,
    is_stock_suspect: false,
    ocr_text: null,
    captured_at: null,
    created_at: "2026-09-30T10:00:00Z",
    is_main: false,
  };
}
