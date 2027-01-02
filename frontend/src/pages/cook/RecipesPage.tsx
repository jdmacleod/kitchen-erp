import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { errorMessage } from "../../api/client";
import { useInbox } from "../../api/inbox";
import {
  floorText,
  formatCostRange,
  known,
  pricedSentence,
  type RecipeCostSummary,
} from "../../api/recipeCosts";
import { servingsText, useRecipes, useRecipesStatus, type RecipeListItem } from "../../api/recipes";
import { Badge } from "../../components/catalog/fields";
import { postedFigure } from "../../components/cook/posted";
import { RecipeBadges } from "../../components/cook/RecipeBadges";
import { RecipeFacetFilters } from "../../components/cook/RecipeFacetFilters";
import { RescanButton, useRescanWithNotice } from "../../components/cook/RescanButton";
import { SegmentedControl } from "../../components/SegmentedControl";
import { Alert, Button, EmptyState, PageHeader, focusRing, tapTarget } from "../../components/ui";
import { formatMoney } from "../../lib/decimal";
import {
  FILTER_KEYS,
  filteredEmptyTitle,
  filtersOn,
  isFiltered,
  readFilters,
  type CompletenessFilter,
  type StatusFilter,
} from "../../lib/recipeFilters";
import { usePageTitle } from "../../lib/usePageTitle";
import { useSearchText } from "../../lib/useSearchText";

const muted = "text-neutral-600 dark:text-neutral-400";

/** Rows shown at first, and added by each Load more (issue 711). */
const PAGE = 50;

/**
 * The recipes list (10, Cook: recipes; UI-7.3–7.6): what each dish costs and how
 * much of that figure is known. Search, status, completeness, tags and folder live
 * in the URL and run on the server; rows are ordered by title. How many rows are
 * shown is in the URL too, so Back returns to the same place in a long list.
 */
export function RecipesPage() {
  usePageTitle("Recipes");
  const [params, setParams] = useSearchParams();
  const filters = readFilters(params);
  const { q, status, completeness, tags, folder } = filters;
  const setParam = (key: string, value: string | string[] | null) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.delete(key);
        for (const v of [value ?? []].flat()) if (v) next.append(key, v);
        // Another search or filter is another list, read from its top.
        if (key !== "shown") next.delete("shown");
        return next;
      },
      { replace: true },
    );

  // The field and ?q= stay in step (lib/useSearchText).
  const [text, setText] = useSearchText(q, (v) => setParam("q", v));

  const list = useRecipes({
    q: q || undefined,
    status: status === "all" ? undefined : status,
    completeness: completeness === "all" ? undefined : completeness,
    tags,
    folder,
  });
  const repo = useRecipesStatus();
  const filtered = isFiltered(filters);
  const on = filtersOn(filters);
  // Below lg the filters fold behind one button, so recipes show on the first screen.
  const [filtersOpen, setFiltersOpen] = useState(false);

  // The palette's "Rescan recipes" lands here with ?rescan=1 (UI-7.17): run it once
  // and drop the parameter so Back does not rescan again.
  const rescan = useRescanWithNotice();
  const askedToRescan = params.get("rescan") === "1";
  useEffect(() => {
    if (!askedToRescan) return;
    setParam("rescan", null);
    rescan.run();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [askedToRescan]);

  // Names waiting (10, Names waiting): the inbox's one recipe row, as the Ingredients list does for skipped rows.
  const waiting = useInbox().data?.items.find((i) => i.kind === "recipe");

  const clearFilters = () => {
    setText("");
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        for (const key of [...FILTER_KEYS, "shown"]) next.delete(key);
        return next;
      },
      { replace: true },
    );
  };

  const counts = repo.data?.counts;
  const withCount = (label: string, n: number | undefined) =>
    n === undefined ? label : `${label} (${n})`;
  const items = list.data?.items ?? [];
  const shown = Math.max(PAGE, Number.parseInt(params.get("shown") ?? "", 10) || 0);
  const onPosted = items.filter((r) => r.cost?.lines_posted).length;

  return (
    <>
      <PageHeader
        title="Recipes"
        description="What each dish costs from the price book, and how much of that figure is known."
      >
        <RescanButton />
      </PageHeader>

      {waiting ? (
        <p
          className="mb-4 text-sm text-neutral-700 dark:text-neutral-300"
          data-testid="names-waiting-line"
        >
          {waiting.title} ·{" "}
          <Link
            to={waiting.action_route}
            className={`${tapTarget} rounded-sm font-medium underline ${focusRing}`}
          >
            {waiting.action_label}
          </Link>
        </p>
      ) : null}

      <PostedPricesLine recipes={onPosted} />

      <div className="mb-4 flex flex-col gap-3">
        <label htmlFor="recipe-search" className="sr-only">
          Search recipes
        </label>
        <input
          id="recipe-search"
          type="text"
          enterKeyHint="search"
          autoComplete="off"
          maxLength={200}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Search by title or path"
          className={`min-h-12 w-full rounded-lg border border-neutral-300 bg-white px-4 text-base dark:border-neutral-700 dark:bg-neutral-900 ${focusRing}`}
        />
        <Button
          variant="secondary"
          className="self-start lg:hidden"
          aria-expanded={filtersOpen}
          aria-controls="recipe-filters"
          onClick={() => setFiltersOpen((v) => !v)}
        >
          {on > 0 ? `Filters (${on} on)` : "Filters"}
        </Button>
        <div
          id="recipe-filters"
          className={`${filtersOpen ? "flex" : "hidden"} flex-col gap-3 lg:flex`}
        >
          <div className="flex flex-wrap gap-3">
            <SegmentedControl<StatusFilter>
              label="Status"
              options={[
                { value: "all", label: withCount("All", repo.data?.total) },
                { value: "parse_error", label: withCount("Can't read", counts?.parse_error) },
                { value: "missing", label: withCount("Missing", counts?.missing) },
              ]}
              value={status}
              onChange={(v) => setParam("status", v === "all" ? null : v)}
            />
            <SegmentedControl<CompletenessFilter>
              label="Completeness"
              options={[
                { value: "all", label: "All" },
                { value: "complete", label: "Complete" },
                { value: "incomplete", label: "Incomplete" },
              ]}
              value={completeness}
              onChange={(v) => setParam("completeness", v === "all" ? null : v)}
            />
          </div>
          <RecipeFacetFilters
            tags={tags}
            folder={folder}
            onTags={(v) => setParam("tag", v)}
            onFolder={(v) => setParam("folder", v)}
          />
        </div>
      </div>

      {list.isPending ? (
        <p role="status" className={`text-sm ${muted}`}>
          Loading…
        </p>
      ) : list.isError ? (
        <Alert tone="error">
          <span className="flex flex-wrap items-center justify-between gap-2">
            <span>Couldn&apos;t load recipes: {errorMessage(list.error)}</span>
            <Button variant="secondary" onClick={() => void list.refetch()}>
              Try again
            </Button>
          </span>
        </Alert>
      ) : items.length === 0 ? (
        filtered ? (
          <EmptyState
            title={filteredEmptyTitle(filters)}
            action={
              <Button variant="secondary" onClick={clearFilters}>
                Clear filters
              </Button>
            }
          />
        ) : (
          // No repository (the directory missing, empty or without .cook files) is an
          // empty state, not an error: the application is working as configured (UI-7.5).
          <EmptyState title="No recipes found" action={<RescanButton />}>
            Point <code className="font-mono">RECIPES_PATH</code> at a Cooklang repository, or run{" "}
            <code className="font-mono">make seed-examples</code> to start with the example recipes.
          </EmptyState>
        )
      ) : (
        <>
          <div className="rounded-lg border border-neutral-200 bg-white dark:border-neutral-800 dark:bg-neutral-900">
            <RecipeRows items={items.slice(0, shown)} sameTitle={repeatedTitles(items)} />
          </div>
          {items.length > shown ? (
            <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
              <Button variant="secondary" onClick={() => setParam("shown", String(shown + PAGE))}>
                Load more
              </Button>
              <span className={muted}>
                Showing {shown} of {items.length}
              </span>
            </div>
          ) : null}
        </>
      )}
    </>
  );
}

/** Titles more than one recipe has: only those rows need their path to tell them apart. */
function repeatedTitles(items: RecipeListItem[]): Set<string> {
  const seen = new Set<string>();
  const again = new Set<string>();
  for (const { title } of items) (seen.has(title) ? again : seen).add(title);
  return again;
}

/** How many of the recipes listed use a posted price, and where to see which to record (issue 612). */
function PostedPricesLine({ recipes }: { recipes: number }) {
  if (recipes === 0) return null;
  return (
    <p className={`mb-4 text-sm ${muted}`} data-testid="posted-prices-line">
      {recipes === 1 ? "1 recipe here uses" : `${recipes} recipes here use`} a posted price ·{" "}
      <Link
        to="/cook/recipes/posted-prices"
        className={`${tapTarget} rounded-sm font-medium underline ${focusRing}`}
      >
        Prices worth recording
      </Link>
    </p>
  );
}

const headCell = `px-3 py-2 text-left text-xs font-semibold ${muted}`;
// Recipe, Servings, Cost, Basket, Known.
const columns =
  "lg:grid-cols-[minmax(0,2.4fr)_minmax(0,0.7fr)_minmax(0,1.1fr)_minmax(0,1fr)_minmax(0,1.3fr)]";

/**
 * The rows: a grid table at lg and wider; below it each row stacks as a block
 * (title and badges, then cost and known), so a phone
 * never scrolls sideways (UI-7.18).
 */
function RecipeRows({ items, sameTitle }: { items: RecipeListItem[]; sameTitle: Set<string> }) {
  return (
    <div role="table" aria-label="Recipes" className="text-sm">
      <div role="rowgroup" className="hidden lg:block">
        <div
          role="row"
          className={`grid border-b border-neutral-200 dark:border-neutral-800 ${columns}`}
        >
          <div role="columnheader" className={headCell}>
            Recipe
          </div>
          <div role="columnheader" className={headCell}>
            Servings
          </div>
          <div role="columnheader" className={`${headCell} lg:text-right`}>
            Cost
          </div>
          <div role="columnheader" className={`${headCell} lg:text-right`}>
            Basket
          </div>
          <div role="columnheader" className={headCell}>
            Known
          </div>
        </div>
      </div>
      <div role="rowgroup" className="divide-y divide-neutral-200 dark:divide-neutral-800">
        {items.map((r) => (
          <RecipeRow key={r.id} recipe={r} showPath={sameTitle.has(r.title)} />
        ))}
      </div>
    </div>
  );
}

/**
 * The list's cost: the counted total ("$4.10", "at least $4.10"), then the posted
 * part beneath it ("+ $2.30 posted", with "some stale" when a posted price is),
 * or "$6.40 posted" alone when nothing is counted. Nothing is said of a posted
 * part a snapshot doesn't carry yet.
 */
function ListCost({ cost, partial }: { cost: RecipeCostSummary; partial: boolean }) {
  const posted = postedFigure(
    cost.posted_consumed_cost,
    cost.posted_consumed_cost_high,
    cost.lines_posted,
  );
  const stale = cost.posted_stale ? <Badge tone="warn">some stale</Badge> : null;
  if (posted && !cost.consumed_cost) {
    return (
      <span className="flex flex-wrap items-center gap-x-2 lg:justify-end">
        <span>
          <span className="lg:hidden">Cost </span>
          {posted} posted
        </span>
        {stale}
      </span>
    );
  }
  return (
    <>
      <span>
        <span className="lg:hidden">Cost </span>
        {floorText(formatCostRange(cost.consumed_cost, cost.consumed_cost_high), partial)}
      </span>
      {posted ? (
        <span
          className={`flex flex-wrap items-center gap-x-2 text-xs lg:justify-end ${muted}`}
          data-testid="posted-part"
        >
          <span>+ {posted} posted</span>
          {stale}
        </span>
      ) : null}
    </>
  );
}

function RecipeRow({ recipe, showPath }: { recipe: RecipeListItem; showPath: boolean }) {
  const cost = recipe.cost;
  const servings = servingsText(recipe);
  const count = cost ? known(cost) : null;
  const partial = count?.partial ?? false;
  return (
    <div
      role="row"
      className={`grid gap-x-3 gap-y-1 px-3 py-3 lg:items-start lg:py-2 ${columns}`}
      data-testid="recipe-row"
    >
      <div role="cell" className="min-w-0">
        <span className="flex flex-wrap items-center gap-2">
          <Link
            to={`/cook/recipes/${recipe.id}`}
            className={`${tapTarget} rounded-md font-semibold underline-offset-2 hover:underline ${focusRing}`}
          >
            {recipe.title}
          </Link>
          <RecipeBadges recipe={recipe} />
        </span>
        {showPath ? (
          <span className={`block truncate font-mono text-xs ${muted}`}>{recipe.path}</span>
        ) : null}
      </div>
      <div
        role="cell"
        className={`text-xs lg:text-sm ${muted} lg:text-neutral-900 lg:dark:text-neutral-100`}
      >
        {servings ? (
          <>
            <span className="lg:hidden">Serves </span>
            {servings}
          </>
        ) : (
          <span aria-label="Servings not given">—</span>
        )}
      </div>
      <div role="cell" className="tabular-nums lg:text-right">
        {cost ? (
          <>
            <ListCost cost={cost} partial={partial} />
            {cost.per_serving ? (
              <span className={`block text-xs ${muted}`}>
                {floorText(formatMoney(cost.per_serving), partial)}{" "}
                {cost.lines_posted ? "counted, per serving" : "per serving"}
              </span>
            ) : null}
            {cost.provisional ? (
              <span className={`block text-xs ${muted}`}>provisional</span>
            ) : null}
          </>
        ) : (
          <span className={muted}>Not costed yet</span>
        )}
      </div>
      <div role="cell" className={`tabular-nums lg:text-right ${cost ? "" : "hidden lg:block"}`}>
        {cost ? (
          <>
            <span className="lg:hidden">Basket </span>
            {floorText(formatCostRange(cost.basket_cost, cost.basket_cost_high), partial)}
          </>
        ) : (
          <span className={muted}>—</span>
        )}
      </div>
      <div
        role="cell"
        className={cost ? (partial ? "text-amber-900 dark:text-amber-200" : "") : "hidden lg:block"}
      >
        {count ? pricedSentence(count.priced, count.counted) : <span className={muted}>—</span>}
      </div>
    </div>
  );
}
