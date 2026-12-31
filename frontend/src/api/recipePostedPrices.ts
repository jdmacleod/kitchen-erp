import { useQuery } from "@tanstack/react-query";
import { api } from "./client";
import { recipeKeys } from "./recipes";

/** A product whose posted price stands in for a real one in some recipe's cost (issue 612). */
export interface PostedPriceUse {
  product: {
    id: string;
    name: string;
    brand: string | null;
    pack_qty: string | null;
    pack_unit: string | null;
    pack_count: number | null;
    piece_name: string | null;
  };
  ingredient_name: string;
  price: string;
  qty: string;
  unit: string;
  store_name: string;
  observed_at: string;
  stale: boolean;
  lines: number;
  recipes: { id: string; title: string }[];
}

/** Most recipes first, as the server orders them. */
export function usePostedPriceUses() {
  return useQuery({
    queryKey: recipeKeys.postedPrices,
    queryFn: () => api<{ items: PostedPriceUse[] }>("/recipes/posted-prices"),
  });
}
