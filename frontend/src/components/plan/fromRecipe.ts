import type { FromRecipeOut, ReferenceProblem } from "../../api/shoppingList";

const whyNot: Record<ReferenceProblem, string> = {
  no_recipe: "there is no recipe where the line points",
  recipe_unreadable: "its recipe can't be read",
  cycle: "its recipe leads back to itself",
  no_quantity: "the line doesn't say how much to use",
  no_yield: "its recipe doesn't say how much it makes",
  bad_yield: "what its recipe makes isn't a weight or a volume",
  yield_unit: "the amount used doesn't convert to what its recipe makes",
};

/**
 * The Notice after a recipe was added: how many were added, merged and skipped,
 * and each recipe it refers to whose ingredients couldn't be added (issue 604).
 */
export function fromRecipeSentence(out: FromRecipeOut, title: string, list?: string): string {
  const to = list ? ` to the ${list} list` : "";
  const parts = [`Added ${out.added} ${out.added === 1 ? "item" : "items"} from ${title}${to}.`];
  if (out.merged > 0)
    parts.push(
      `${out.merged} merged into ${out.merged === 1 ? "an item" : "items"} already on the list.`,
    );
  const unmapped = unmappedLines(out);
  if (unmapped > 0)
    parts.push(`${unmapped} unmapped ${unmapped === 1 ? "line" : "lines"} skipped.`);
  for (const line of out.skipped) {
    if (line.reason !== "recipe") continue;
    const why = line.problem ? `: ${whyNot[line.problem]}` : "";
    parts.push(`Nothing was added for ${line.recipe_title ?? line.raw_name}${why}.`);
  }
  return parts.join(" ");
}

/** The skipped lines a person can resolve by naming their ingredient. */
export function unmappedLines(out: FromRecipeOut): number {
  return out.skipped.filter((line) => line.reason === "unmatched").length;
}
