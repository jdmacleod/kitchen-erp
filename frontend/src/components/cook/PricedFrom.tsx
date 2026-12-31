import type { CostLine } from "../../api/recipeCosts";
import { MadeFromWords } from "./MadeFromWords";

const muted = "text-neutral-600 dark:text-neutral-400";

/**
 * What a line was priced from when that isn't its own ingredient: an alternative in its
 * note, a kind of the ingredient (issue 525), or what the ingredient is made from.
 */
export function PricedFrom({ line }: { line: CostLine }) {
  const name = line.line.ingredient_name ?? line.line.raw_name;
  return (
    <>
      {line.alternative ? (
        <span className={`block text-xs ${muted}`} data-testid="priced-as">
          Priced as {line.alternative}: {name} has no price.
        </span>
      ) : null}
      {line.kind_used ? (
        <span className={`block text-xs ${muted}`} data-testid="priced-as-kind">
          Priced as {line.kind_used}, a kind of {name}
          {/* A pin chose the kind; its own price may exist. */}
          {line.pinned ? "." : `: no ${name} product has a price yet.`}
        </span>
      ) : null}
      {line.made_from ? <MadeFromWords line={line} source={line.made_from} /> : null}
    </>
  );
}
