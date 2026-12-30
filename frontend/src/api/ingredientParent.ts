import { useMutation, useQueryClient } from "@tanstack/react-query";
import { catalogKeys, type Ingredient } from "./catalog";
import { api } from "./client";
import { recipeKeys } from "./recipes";

export interface RelatedIngredient {
  id: string;
  name: string;
}

/** What an ingredient is a kind of, and the kinds of it: bourbon and whiskey (issue 525). */
export interface IngredientWithKinds extends Ingredient {
  parent?: RelatedIngredient | null;
  kinds?: RelatedIngredient[];
  /** After a change: recipes costed again, and those that couldn't be. */
  recomputed?: number | null;
  recompute_failed?: number | null;
}

/** Set what an ingredient is a kind of, or clear it with null; recipes on either are costed again. */
export function useSetParent(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (parentId: string | null) =>
      api<IngredientWithKinds>(
        `/ingredients/${encodeURIComponent(id)}/parent`,
        parentId ? { method: "PUT", body: { parent_id: parentId } } : { method: "DELETE" },
      ),
    onSuccess: (updated) => {
      client.setQueryData(catalogKeys.ingredient(id), updated);
      // The parent's page lists its kinds.
      void client.invalidateQueries({ queryKey: [...catalogKeys.ingredients, "detail"] });
      void client.invalidateQueries({ queryKey: recipeKeys.all });
    },
  });
}
