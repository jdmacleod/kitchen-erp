import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { errorMessage, isApiError } from "../../api/client";
import { useCurrentOffers } from "../../api/flyerOffers";
import {
  COST_BASES,
  basisLabel,
  useRecipeCost,
  useRecipeCostHistory,
  type CostBasis,
} from "../../api/recipeCosts";
import {
  servingsText,
  useRecipe,
  useDismissRelink,
  useRelinkRecipe,
  type Recipe,
} from "../../api/recipes";
import { CostSummaryLine } from "../../components/cook/CostSummaryLine";
import { CostTable, CostTotals } from "../../components/cook/CostTable";
import { hasPosted } from "../../components/cook/posted";
import { RecipeBadges } from "../../components/cook/RecipeBadges";
import { MakesMeta, UsedIn, YieldHint } from "../../components/cook/RecipeMakes";
import { RemoveRecipe } from "../../components/cook/RemoveRecipe";
import { RenderedRecipe } from "../../components/cook/RenderedRecipe";
import { RescanButton } from "../../components/cook/RescanButton";
import { SnapshotChart, snapshotPoints } from "../../components/cook/SnapshotChart";
import { useNotice } from "../../components/Notice";
import { AddRecipeToListPanel } from "../../components/plan/AddToListPanel";
import { KitchenTag } from "../../components/plan/KitchenTag";
import { SegmentedControl } from "../../components/SegmentedControl";
import {
  Alert,
  Button,
  EmptyState,
  focusRing,
  PageHeader,
  sectionHeading,
} from "../../components/ui";
import { formatRelative } from "../../lib/format";
import { useCurrentKitchen, usePlanBuilt } from "../../lib/kitchen";
import { usePageTitle } from "../../lib/usePageTitle";

const muted = "text-neutral-600 dark:text-neutral-400";

function parseBasis(value: string | null): CostBasis {
  return value === "average" || value === "cheapest" || value === "offers" ? value : "latest";
}

export function RecipeDetailPage() {
  const { id } = useParams<{ id: string }>();
  const recipe = useRecipe(id);
  usePageTitle(recipe.data?.title ?? "Recipe");

  if (recipe.isPending) {
    return (
      <>
        <Breadcrumb />
        <PageHeader title="Recipe" />
        <p role="status" className={`text-sm ${muted}`}>
          Loading…
        </p>
      </>
    );
  }
  if (recipe.isError) {
    const missing = isApiError(recipe.error) && recipe.error.status === 404;
    return (
      <>
        <Breadcrumb />
        <PageHeader title="Recipe" />
        {missing ? (
          <EmptyState title="No such recipe">
            <Link to="/cook/recipes" className={`rounded-md underline ${focusRing}`}>
              Back to recipes
            </Link>
          </EmptyState>
        ) : (
          <Alert tone="error">
            <span className="flex flex-wrap items-center justify-between gap-2">
              <span>Couldn&apos;t load this recipe: {errorMessage(recipe.error)}</span>
              <Button variant="secondary" onClick={() => void recipe.refetch()}>
                Try again
              </Button>
            </span>
          </Alert>
        )}
      </>
    );
  }
  return <RecipeDetail recipe={recipe.data} />;
}

function Breadcrumb() {
  return (
    <nav aria-label="Breadcrumb" className={`mb-2 text-sm ${muted}`}>
      <span>Cook</span> <span aria-hidden="true">/</span>{" "}
      <Link
        to="/cook/recipes"
        className={`inline-flex min-h-11 items-center rounded-sm underline lg:min-h-0 ${focusRing}`}
      >
        Recipes
      </Link>
    </nav>
  );
}

/**
 * The recipe page (10, Recipe page; UI-7.7–7.9, 7.13, 7.15): the rendered file
 * beside the cost table at 1024px and wider, with the cost table in the wider
 * column. Below that it is one column, the recipe first with the cost in one line
 * above it, leading to the cost section after the steps (issue 710).
 */
function RecipeDetail({ recipe }: { recipe: Recipe }) {
  const [params, setParams] = useSearchParams();
  const asked = parseBasis(params.get("basis"));
  const setBasis = (b: CostBasis) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (b === "latest") next.delete("basis");
        else next.set("basis", b);
        return next;
      },
      { replace: true },
    );

  // "Kitchen: All · {name}" beside the basis (17, 4A; UI-8.8): All by default and
  // kept in the URL; with a kitchen chosen the cost is computed on demand with
  // prices at its locations only, and never snapshotted, so the history stays out.
  const kitchen = useCurrentKitchen();
  const requested = params.get("home_base_id") ?? "";
  const scoped = kitchen.kitchens.find((k) => k.id === requested) ?? null;
  const setKitchen = (id: string) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (id) next.set("home_base_id", id);
        else next.delete("home_base_id");
        return next;
      },
      { replace: true },
    );

  // A basis without a snapshot is computed inside the call, so "Costing…" shows
  // until it answers (UI-7.8). A missing file keeps its last snapshot.
  // This week's offers are a kitchen's (X2): offered only with a kitchen chosen that
  // has offers (X5), and read as Latest without a kitchen. A line with no offer
  // takes its latest price, so the basis stands while the offers load.
  const offers = useCurrentOffers(scoped?.id);
  const basis: CostBasis = asked === "offers" && !scoped ? "latest" : asked;
  const showOffers = scoped !== null && ((offers.data?.length ?? 0) > 0 || basis === "offers");
  const bases: CostBasis[] = showOffers ? [...COST_BASES, "offers"] : [...COST_BASES];
  const cost = useRecipeCost(recipe.id, basis, true, scoped?.id ?? "");
  const history = useRecipeCostHistory(recipe.id, basis, scoped === null);
  const points = snapshotPoints(history.data?.items ?? [], cost.data);

  // "Add to list" with a Scale field once Plan is built (10; UI-8.4).
  const plan = usePlanBuilt();
  const [addingToList, setAddingToList] = useState(false);

  const servings = servingsText(recipe);
  const meta = (
    <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
      <span className="font-mono text-xs">{recipe.path}</span>
      {servings ? (
        <>
          <span aria-hidden="true">·</span>
          <span>Serves {servings}</span>
        </>
      ) : null}
      {recipe.makes?.text ? (
        <>
          <span aria-hidden="true">·</span>
          <MakesMeta recipe={recipe} />
        </>
      ) : null}
      <span aria-hidden="true">·</span>
      <span>
        Indexed{" "}
        <time dateTime={recipe.last_indexed_at}>{formatRelative(recipe.last_indexed_at)}</time>
      </span>
    </span>
  );

  return (
    <>
      <Breadcrumb />
      <PageHeader
        title={recipe.title}
        description={
          <span className="flex flex-col gap-1">
            <RecipeBadges recipe={recipe} />
            {meta}
          </span>
        }
      >
        <div className="flex flex-wrap gap-2">
          {recipe.status === "missing" ? <RemoveRecipe recipe={recipe} /> : null}
          {plan && recipe.status !== "missing" ? (
            <Button onClick={() => setAddingToList((v) => !v)} aria-expanded={addingToList}>
              Add to list
            </Button>
          ) : null}
          <RescanButton />
        </div>
      </PageHeader>

      {recipe.status === "parse_error" ? (
        <Alert tone="warn" className="mb-4">
          This file can&apos;t be read: {recipe.parse_error_message ?? "the parser gave no message"}
          .
        </Alert>
      ) : null}
      {recipe.status === "missing" ? <MissingAlert recipe={recipe} /> : null}
      <YieldHint recipe={recipe} />
      {addingToList ? (
        <div className="mb-4">
          <AddRecipeToListPanel recipe={recipe} onClose={() => setAddingToList(false)} />
        </div>
      ) : null}

      <div className="flex flex-col gap-6 lg:grid lg:grid-cols-[1fr_1.4fr] lg:items-start">
        <div className="flex min-w-0 flex-col gap-6">
          <CostSummaryLine cost={cost.data} error={cost.error} costing={cost.isPending} />
          <RenderedRecipe recipe={recipe} id="recipe" />
        </div>
        <div className="flex min-w-0 flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2
              id="cost"
              className={`${sectionHeading} flex scroll-mt-20 flex-wrap items-center gap-2 lg:scroll-mt-4`}
            >
              <span>Cost</span>
              {scoped ? <KitchenTag name={scoped.name} /> : null}
            </h2>
            <div className="flex flex-wrap items-center gap-2">
              <SegmentedControl<CostBasis>
                label="Basis"
                options={bases.map((b) => ({ value: b, label: basisLabel[b] }))}
                value={basis}
                onChange={setBasis}
              />
              {kitchen.built && kitchen.kitchens.length > 0 ? (
                <SegmentedControl
                  label="Kitchen"
                  value={scoped?.id ?? ""}
                  onChange={setKitchen}
                  options={[
                    { value: "", label: "All" },
                    ...kitchen.kitchens.map((k) => ({ value: k.id, label: k.name })),
                  ]}
                />
              ) : null}
            </div>
          </div>
          {scoped ? (
            <p className={`text-sm ${muted}`} data-testid="kitchen-cost-note">
              Prices at {scoped.name}&apos;s stores only, worked out now and not kept as a snapshot.
            </p>
          ) : null}
          {recipe.status === "parse_error" && cost.data ? (
            <p className={`text-sm ${muted}`}>Showing the last version that could be read.</p>
          ) : null}
          {cost.isError ? (
            <Alert tone="error">
              <span className="flex flex-wrap items-center justify-between gap-2">
                <span>Couldn&apos;t cost this recipe: {errorMessage(cost.error)}</span>
                <Button variant="secondary" onClick={() => void cost.refetch()}>
                  Try again
                </Button>
              </span>
            </Alert>
          ) : (
            <>
              <CostTotals cost={cost.data} costing={cost.isPending} />
              {cost.data ? <CostTable cost={cost.data} recipe={recipe} /> : null}
              {scoped ? null : history.isError ? (
                <Alert tone="error">
                  Couldn&apos;t load the cost history: {errorMessage(history.error)}
                </Alert>
              ) : (
                <SnapshotChart points={points} posted={hasPosted(cost.data)} />
              )}
            </>
          )}
          <UsedIn recipe={recipe} />
        </div>
      </div>
    </>
  );
}

/**
 * The missing recipe's neutral alert with its relink proposal (10, States; UI-7.15).
 * "Not the same" dismisses the proposal on the server, so no later scan proposes
 * that file for this recipe again (package 8).
 */
function MissingAlert({ recipe }: { recipe: Recipe }) {
  const relink = useRelinkRecipe(recipe.id);
  const dismiss = useDismissRelink(recipe.id);
  const notice = useNotice();
  const proposal = recipe.relink;
  const busy = relink.isPending || dismiss.isPending;
  return (
    <Alert tone="info" className="mb-4">
      <span className="flex flex-col gap-2">
        <span>
          This file is no longer in the repository. Its costs and pins are kept until you remove it.
        </span>
        {proposal ? (
          <span
            className="flex flex-wrap items-center gap-x-3 gap-y-1"
            data-testid="relink-proposal"
          >
            <span>
              Is it now ‘{proposal.title}’ (
              <span className="font-mono text-xs">{proposal.path}</span>)?
            </span>
            <Button
              variant="secondary"
              disabled={busy}
              onClick={() =>
                relink.mutate(proposal.target_id, {
                  onSuccess: () =>
                    notice.show({ tone: "success", message: `Relinked to ${proposal.title}.` }),
                  onError: (e) =>
                    notice.show({ tone: "error", message: `Couldn't relink: ${errorMessage(e)}` }),
                })
              }
            >
              {relink.isPending ? "Relinking…" : "Relink"}
            </Button>
            <Button
              variant="ghost"
              disabled={busy}
              onClick={() =>
                dismiss.mutate(undefined, {
                  onError: (e) =>
                    notice.show({
                      tone: "error",
                      message: `Couldn't dismiss the proposal: ${errorMessage(e)}`,
                    }),
                })
              }
            >
              {dismiss.isPending ? "Dismissing…" : "Not the same"}
            </Button>
          </span>
        ) : null}
      </span>
    </Alert>
  );
}
