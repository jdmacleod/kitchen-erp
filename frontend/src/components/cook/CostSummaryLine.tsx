import { errorMessage } from "../../api/client";
import {
  floorText,
  formatCostRange,
  known,
  pricedSentence,
  type RecipeCost,
} from "../../api/recipeCosts";
import { formatMoney } from "../../lib/decimal";
import { focusRing } from "../ui";
import { postedFigure } from "./posted";

/** "at least $2.54 per serving", the whole dish with no servings, or the posted part alone. */
function figure(cost: RecipeCost, partial: boolean): string {
  const { per_serving, consumed_cost, consumed_cost_high, ...posted } = cost.totals;
  if (per_serving) return `${floorText(formatMoney(per_serving), partial)} per serving`;
  if (consumed_cost) return floorText(formatCostRange(consumed_cost, consumed_cost_high), partial);
  const listed = postedFigure(
    posted.posted_consumed_cost,
    posted.posted_consumed_cost_high,
    cost.completeness.lines_posted,
  );
  return listed ? `${listed} posted` : "No cost yet";
}

/**
 * The cost in one line above the recipe on a phone, where the cost section comes
 * after the steps (10, Phone; issue 710). It leads to that section.
 */
export function CostSummaryLine({
  cost,
  error,
  costing,
}: {
  cost: RecipeCost | undefined;
  error: unknown;
  costing: boolean;
}) {
  const count = cost ? known(cost.completeness) : null;
  return (
    <p
      className="flex flex-wrap items-center gap-x-2 rounded-lg border border-neutral-200 bg-white px-4 py-1 text-sm lg:hidden dark:border-neutral-800 dark:bg-neutral-900"
      data-testid="cost-summary"
    >
      {cost && count ? (
        <>
          <span className="font-semibold tabular-nums">{figure(cost, count.partial)}</span>
          <span aria-hidden="true">·</span>
          <span className={count.partial ? "text-amber-800 dark:text-amber-300" : ""}>
            {pricedSentence(count.priced, count.counted)}
          </span>
        </>
      ) : (
        <span>
          {error ? `Couldn't cost this recipe: ${errorMessage(error)}` : costing ? "Costing…" : "—"}
        </span>
      )}
      <a
        href="#cost"
        className={`ml-auto inline-flex min-h-11 items-center rounded-sm font-medium underline ${focusRing}`}
      >
        See the cost
      </a>
    </p>
  );
}
