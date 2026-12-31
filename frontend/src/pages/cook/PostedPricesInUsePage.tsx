import { Fragment } from "react";
import { Link } from "react-router";
import { errorMessage } from "../../api/client";
import { linesInRecipes } from "../../api/recipeNames";
import { usePostedPriceUses, type PostedPriceUse } from "../../api/recipePostedPrices";
import { Badge } from "../../components/catalog/fields";
import {
  Alert,
  Button,
  EmptyState,
  PageHeader,
  focusRing,
  secondaryLinkClass,
  tapTarget,
} from "../../components/ui";
import { formatMoney, stripZeros } from "../../lib/decimal";
import { formatDate } from "../../lib/format";
import { usePageTitle } from "../../lib/usePageTitle";
import type { ShelfPriceState } from "../purchases/ShelfPricePage";

const muted = "text-neutral-600 dark:text-neutral-400";
const HERE = "/cook/recipes/posted-prices";
const RECIPES_SHOWN = 3;

/**
 * Prices worth recording (10; issue 612): the products whose posted price a recipe's
 * cost rests on, most recipes first, so a person knows which few prices to log.
 */
export function PostedPricesInUsePage() {
  usePageTitle("Prices worth recording");
  const uses = usePostedPriceUses();
  const items = uses.data?.items ?? [];
  return (
    <>
      <nav aria-label="Breadcrumb" className={`mb-2 text-sm ${muted}`}>
        <span>Cook</span> <span aria-hidden="true">/</span>{" "}
        <Link
          to="/cook/recipes"
          className={`inline-flex min-h-11 items-center rounded-sm underline lg:min-h-0 ${focusRing}`}
        >
          Recipes
        </Link>
      </nav>
      <PageHeader
        title="Prices worth recording"
        description="Recipes use these stores' listed prices because there is no receipt or shelf price. Record one, and the recipes using it are costed from that instead."
      />
      {uses.isPending ? (
        <p role="status" className={`text-sm ${muted}`}>
          Loading…
        </p>
      ) : uses.isError ? (
        <Alert tone="error">
          <span className="flex flex-wrap items-center justify-between gap-2">
            <span>Couldn&apos;t load the prices: {errorMessage(uses.error)}</span>
            <Button variant="secondary" onClick={() => void uses.refetch()}>
              Try again
            </Button>
          </span>
        </Alert>
      ) : items.length === 0 ? (
        <EmptyState title="No recipe rests on a posted price">
          Every price the recipes use is from a receipt or a shelf.
        </EmptyState>
      ) : (
        <ul
          aria-label="Prices worth recording"
          className="divide-y divide-neutral-200 rounded-lg border border-neutral-200 bg-white dark:divide-neutral-800 dark:border-neutral-800 dark:bg-neutral-900"
        >
          {items.map((use) => (
            <PriceRow key={use.product.id} use={use} />
          ))}
        </ul>
      )}
    </>
  );
}

function PriceRow({ use }: { use: PostedPriceUse }) {
  const { product, recipes } = use;
  const each = use.unit === "each" && stripZeros(use.qty) === "1";
  const more = recipes.length - RECIPES_SHOWN;
  const arrival: ShelfPriceState = { from: HERE, product };
  const link = `${tapTarget} rounded-sm underline ${focusRing}`;
  return (
    <li className="flex flex-col gap-3 px-3 py-3 text-sm sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0">
        <Link to={`/catalog/products/${product.id}`} className={`${link} font-semibold`}>
          {product.name}
        </Link>
        <p className={muted}>{use.ingredient_name}</p>
        <p className="flex flex-wrap items-center gap-x-2">
          <span>
            Posted {formatMoney(use.price)}
            {each ? "" : ` for ${stripZeros(use.qty)} ${use.unit}`} at {use.store_name},{" "}
            {formatDate(use.observed_at)}
          </span>
          {use.stale ? <Badge tone="warn">stale</Badge> : null}
        </p>
        <p className={muted}>
          {linesInRecipes(use.lines, recipes.length)}:{" "}
          {recipes.slice(0, RECIPES_SHOWN).map((r, i) => (
            <Fragment key={r.id}>
              {i > 0 ? ", " : ""}
              <Link to={`/cook/recipes/${r.id}`} className={link}>
                {r.title}
              </Link>
            </Fragment>
          ))}
          {more > 0 ? ` and ${more} more` : ""}
        </p>
      </div>
      <Link
        to="/shop/shelf-prices"
        state={arrival}
        aria-label={`Log shelf price for ${product.name}`}
        className={`${secondaryLinkClass} shrink-0 self-start`}
      >
        Log shelf price
      </Link>
    </li>
  );
}
