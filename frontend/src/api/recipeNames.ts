import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { catalogKeys, type IngredientSummary } from "./catalog";
import { api } from "./client";
import type { NewIngredientInput } from "./newIngredient";
import { recipeKeys, type ResolveRecipeRef } from "./recipes";

/** What moving a name to another ingredient would change (issue 524). */
export interface NameUse {
  name_norm: string;
  ingredient: IngredientSummary;
  /** Its plurals in recipes, which follow it. */
  other_names: string[];
  lines: number;
  recipes: ResolveRecipeRef[];
  pins: number;
  /** The ingredient's own name, which can't move. */
  own_name: boolean;
}

export interface NameMove {
  name_norm: string;
  ingredient: IngredientSummary;
  lines: number;
  recipes: number;
  unpinned: number;
}

export type NameMoveInput = { name_norm: string; from_ingredient_id: string } & (
  { ingredient_id: string } | { ingredient: NewIngredientInput }
);

/** Read each time the panel opens: what will move is never a remembered answer. */
export function useNameUse(nameNorm: string, ingredientId: string) {
  return useQuery({
    queryKey: [...recipeKeys.resolve, "move", nameNorm, ingredientId],
    queryFn: () =>
      api<NameUse>(
        `/recipes/resolve/move?${new URLSearchParams({ name_norm: nameNorm, ingredient_id: ingredientId })}`,
      ),
    gcTime: 0,
  });
}

export function useMoveName() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: NameMoveInput) =>
      api<NameMove>("/recipes/resolve/move", { method: "POST", body: input }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: recipeKeys.all });
      void client.invalidateQueries({ queryKey: catalogKeys.ingredients });
    },
  });
}

/** "1 line in 1 recipe", "34 lines in 9 recipes". */
export function linesInRecipes(lines: number, recipes: number): string {
  return `${lines} ${lines === 1 ? "line" : "lines"} in ${recipes} ${recipes === 1 ? "recipe" : "recipes"}`;
}
