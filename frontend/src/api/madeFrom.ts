import { useMutation, useQueryClient } from "@tanstack/react-query";
import { catalogKeys, type Ingredient } from "./catalog";
import { api } from "./client";
import { recipeKeys } from "./recipes";

/** One of `ingredient_name` gives `qty` `unit` of the ingredient carrying this (issue 524). */
export interface MadeFrom {
  ingredient_id: string;
  ingredient_name: string;
  qty: string;
  unit: string;
  confirmed: boolean;
}

export interface MadeFromInput {
  ingredient_id: string;
  qty: string;
  unit: string;
  confirmed: boolean;
}

export interface IngredientMadeFrom extends Ingredient {
  made_from?: MadeFrom | null;
  /** After a change: recipes costed again, and those that couldn't be. */
  recomputed?: number | null;
  recompute_failed?: number | null;
}

/** Set what an ingredient is made from, or clear it with null; recipes on it are costed again. */
export function useSetMadeFrom(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: MadeFromInput | null) =>
      api<IngredientMadeFrom>(
        `/ingredients/${encodeURIComponent(id)}/made-from`,
        input ? { method: "PUT", body: input } : { method: "DELETE" },
      ),
    onSuccess: (updated) => {
      client.setQueryData(catalogKeys.ingredient(id), updated);
      void client.invalidateQueries({ queryKey: recipeKeys.all });
    },
  });
}
