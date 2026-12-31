// Naming new products in bulk from the to-identify queue (04, 2I; #88).

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { IngredientCreateInput, IngredientMatch } from "./catalog";
import { api } from "./client";
import { invalidateObservations } from "./observations";
import { invalidatePurchases, purchaseKeys } from "./purchases";

/** A printed word shown as another in the suggested name (issue 384). */
export interface NameChange {
  index: number;
  printed: string;
  shown: string;
  source: "learned" | "spelling" | "vocabulary" | "store_prefix";
}

/** An existing product a row may be (issue 386). */
export interface NamingCandidate {
  id: string;
  name: string;
  brand: string | null;
  pack_qty: string | null;
  pack_unit: string | null;
}

/** A waiting group with the product its wording suggests. */
export interface NamingRow {
  vendor: { id: string; name: string };
  raw_text_norm: string | null;
  line_count: number;
  raw_text: string | null;
  name: string;
  /** The printed words the name is built from, and each one it shows differently. */
  name_words: string[];
  name_changes: NameChange[];
  /** A known brand the wording starts with, taken off the name (issue 390). */
  brand: string | null;
  ingredient: IngredientMatch | null;
  pack_qty: string | null;
  pack_unit: string | null;
  /** The barcode the group's lines print that no product holds yet (issue 456). */
  barcode?: string | null;
  /** The model's suggestion, once asked for (N2, N3). */
  model: {
    status: "asking" | "done" | "failed";
    name: string | null;
    ingredient: IngredientMatch | null;
  } | null;
  /** Products the suggested ingredient already has, closest first (issue 386). */
  candidates: NamingCandidate[];
  /** When the group's latest line was bought (issue 389). */
  latest_at: string | null;
  /** Every field from a sure source: all words read, the ingredient named outright. */
  confident: boolean;
}

export type NameProductRow = {
  vendor_id: string;
  raw_text_norm: string;
  name: string;
  brand?: string;
  pack_qty?: string;
  pack_unit?: string;
  barcode?: string;
  /** Create it even though a product of the same name and ingredient exists (issue 179). */
  allow_duplicate?: boolean;
  /** Learned expansions the person undid, offered less from now on (issue 384). */
  forget_words?: { word: string; expansion: string }[];
} & ({ ingredient_id: string } | { ingredient: IngredientCreateInput } | { product_id: string });

export interface NamedProduct {
  vendor_id: string;
  raw_text_norm: string;
  product_id: string | null;
  applied: number;
  /** `product_exists` carries the product with the same name and ingredient (issue 179). */
  error: {
    code: string;
    message: string;
    product?: { id: string; name: string; brand: string | null } | null;
  } | null;
}

export function useNamingRows(enabled: boolean) {
  return useQuery({
    queryKey: [...purchaseKeys.toIdentify, "naming"],
    queryFn: () => api<{ items: NamingRow[] }>("/to-identify/naming"),
    select: (data) => data.items,
    enabled,
    // The worker answers one line at a time; look again while any is waiting.
    refetchInterval: (query) =>
      query.state.data?.items.some((r) => r.model?.status === "asking") ? 3000 : false,
  });
}

/** Ask the model about the rows the wording couldn't name (N3). */
export function useSuggestNames() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => api<{ queued: number }>("/to-identify/naming/suggest", { method: "POST" }),
    onSuccess: () =>
      void client.invalidateQueries({ queryKey: [...purchaseKeys.toIdentify, "naming"] }),
  });
}

export function useNameProducts() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (rows: NameProductRow[]) =>
      api<{ results: NamedProduct[] }>("/to-identify/name-products", {
        method: "POST",
        body: { rows },
      }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: purchaseKeys.toIdentify });
      void client.invalidateQueries({ queryKey: ["products"] });
      void client.invalidateQueries({ queryKey: ["ingredients"] });
      invalidatePurchases(client, "all");
      invalidateObservations(client);
    },
  });
}

/** A word completing the one being typed in a Name (issue 385). */
export interface WordCompletion {
  word: string;
  source: "learned" | "vocabulary";
}

/** Completions for the word being typed; off until two letters are typed. */
export function useNameWords(vendorId: string, prefix: string) {
  const trimmed = prefix.trim();
  return useQuery({
    queryKey: [...purchaseKeys.toIdentify, "naming", "words", vendorId, trimmed],
    queryFn: () =>
      api<{ items: WordCompletion[] }>(
        `/to-identify/naming/words?vendor_id=${encodeURIComponent(vendorId)}&prefix=${encodeURIComponent(trimmed)}`,
      ),
    select: (data) => data.items,
    enabled: /^\p{L}{2,}$/u.test(trimmed),
    staleTime: 30_000,
    placeholderData: (previous) => previous,
  });
}

/** Known brands starting with what was typed in a row's Brand (issue 390). */
export function useBrandCompletions(prefix: string) {
  const trimmed = prefix.trim();
  return useQuery({
    queryKey: [...purchaseKeys.toIdentify, "naming", "brands", trimmed],
    queryFn: () =>
      api<{ items: string[] }>(`/to-identify/naming/brands?prefix=${encodeURIComponent(trimmed)}`),
    select: (data) => data.items,
    enabled: trimmed.length >= 2,
    staleTime: 60_000,
    placeholderData: (previous) => previous,
  });
}
