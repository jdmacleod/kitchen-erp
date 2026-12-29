import { useRef, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { productTitle } from "../../api/catalog";
import { errorMessage, isApiError } from "../../api/client";
import {
  formatCostRange,
  known,
  pricedSentence,
  type CostLine,
  type RecipeCost,
  type UsdaLineOffer,
} from "../../api/recipeCosts";
import {
  formatQuantity,
  lineText,
  resolvedSentence,
  useDeletePin,
  useSetPin,
  type Recipe,
  type RecipePin,
} from "../../api/recipes";
import { unitAmount } from "../../api/recipeSources";
import { useUsdaDecision } from "../../api/usdaReview";
import { formatMoney, isZero, mul, roundTo, stripZeros } from "../../lib/decimal";
import { formatDate } from "../../lib/format";
import { Badge } from "../catalog/fields";
import { useNotice } from "../Notice";
import { formatUnitPrice } from "../pricebook/PriceAge";
import { Alert, Button, focusRing, tapTarget } from "../ui";
import { MadeFromWords } from "./MadeFromWords";
import { MoveName } from "./MoveName";
import { DecisionPicker, useNameDecision } from "./NameDecision";
import { PinPicker } from "./PinPicker";
import { hintText, PostedBadge, postedFigure, postedHeader } from "./posted";
import {
  fromRecipe,
  RecipeRefCell,
  SourceCell,
  SourceWords,
  sourcedPostedSentence,
} from "./recipeSource";

const muted = "text-neutral-600 dark:text-neutral-400";
const squash = "text-amber-900 dark:text-amber-200";

/** "12%" of the consumed cost resting on unconfirmed bridges, or null at zero. */
export function unconfirmedPercent(share: string): string | null {
  if (isZero(share)) return null;
  const pct = stripZeros(roundTo(mul(share, "100"), 0));
  return `${pct === "0" ? "<1" : pct}%`;
}

/**
 * The totals strip (10, Cost table): Consumed, Basket, Per serving, Known, and
 * the unconfirmed share in squash when above zero. While any line that counts
 * has no cost, each figure is a floor and reads "at least $20.90". Lines costed
 * with no yield are counted once here rather than captioned on every row. A
 * provisional snapshot carries a neutral "Provisional" badge with its reason
 * (UI-7.4).
 */
export function CostTotals({ cost, costing }: { cost: RecipeCost | undefined; costing: boolean }) {
  const unconfirmed = cost ? unconfirmedPercent(cost.unconfirmed_share) : null;
  const count = cost ? known(cost.completeness) : null;
  const partial = count?.partial ?? false;
  const totals = cost?.totals;
  const posted = cost?.completeness.lines_posted;
  const made = cost?.makes_unit_cost ?? null;
  return (
    <section
      aria-label="Totals"
      className="flex flex-col gap-2 rounded-lg border border-neutral-200 bg-white p-4 dark:border-neutral-800 dark:bg-neutral-900"
      data-testid="cost-totals"
    >
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Figure
          label="Consumed"
          costing={costing}
          partial={partial}
          value={totals ? formatCostRange(totals.consumed_cost, totals.consumed_cost_high) : null}
          posted={postedFigure(
            totals?.posted_consumed_cost,
            totals?.posted_consumed_cost_high,
            posted,
          )}
        />
        <Figure
          label="Basket"
          costing={costing}
          partial={partial}
          value={totals ? formatCostRange(totals.basket_cost, totals.basket_cost_high) : null}
          posted={postedFigure(totals?.posted_basket_cost, totals?.posted_basket_cost_high, posted)}
        />
        <Figure
          label={posted ? "Counted, per serving" : "Per serving"}
          costing={costing}
          partial={partial}
          value={totals?.per_serving ? formatMoney(totals.per_serving) : null}
        />
        {made ? (
          <Figure
            label={`Per ${made.unit} made`}
            costing={costing}
            partial={made.partial}
            value={unitAmount(made)}
            note={made.source_basis === "latest" ? "latest prices" : null}
          />
        ) : null}
        <div className="flex min-w-0 flex-col">
          <dt className={`text-xs ${muted}`}>Known</dt>
          <dd className={`text-sm ${partial ? squash : ""}`} data-testid="known">
            {costing ? "Costing…" : count ? knownText(count) : "—"}
          </dd>
        </div>
      </dl>
      {cost && !costing ? <YieldNote cost={cost} /> : null}
      {unconfirmed ? (
        <p className={`text-sm ${squash}`} data-testid="unconfirmed-share">
          {unconfirmed} rests on unconfirmed bridges
        </p>
      ) : null}
      {cost?.provisional ? (
        <p className="flex flex-wrap items-center gap-2 text-sm">
          <Badge>Provisional</Badge>
          <span className={muted}>The file has uncommitted changes.</span>
        </p>
      ) : null}
    </section>
  );
}

/** What a total reads: the figure, "Costing…", its posted part alone, or "at least" it. */
function figureShown(
  value: string | null,
  counted: string | null,
  costing: boolean,
  partial: boolean,
  posted: string | null,
): ReactNode {
  if (costing) return "Costing…";
  if (!counted && posted) return `${posted} posted`;
  if (counted && partial)
    return (
      <>
        <span className={`block text-xs font-normal ${squash}`}>at least</span>
        {counted}
      </>
    );
  return value ?? "—";
}

/** "12 of 12 lines priced · 1 from an incomplete recipe". */
function knownText(count: ReturnType<typeof known>): string {
  const base = pricedSentence(count.priced, count.counted);
  if (count.fromPartial === 0) return base;
  return `${base} · ${count.fromPartial} from ${count.fromPartial === 1 ? "an incomplete recipe" : "incomplete recipes"}`;
}

/**
 * One total; "at least" above it while lines are missing, since it is then a
 * floor. A posted part follows as "+ $2.30 posted"; with nothing counted, the
 * figure is the posted part alone: "$6.40 posted".
 */
function Figure({
  label,
  value,
  costing,
  partial,
  posted = null,
  note = null,
}: {
  label: string;
  value: string | null;
  costing: boolean;
  partial: boolean;
  posted?: string | null;
  note?: string | null;
}) {
  const counted = value && value !== "—" ? value : null;
  const shown = figureShown(value, counted, costing, partial, posted);
  return (
    <div className="flex min-w-0 flex-col">
      <dt className={`text-xs ${muted}`}>{label}</dt>
      <dd className="text-lg font-semibold tabular-nums">
        {shown}
        {!costing && counted && posted ? (
          <span className={`block text-xs font-normal ${muted}`}>+ {posted} posted</span>
        ) : null}
        {!costing && note ? (
          <span className={`block text-xs font-normal ${muted}`}>{note}</span>
        ) : null}
      </dd>
    </div>
  );
}

/** How many costed lines assume no trim or cooking loss, said once for the table. */
function YieldNote({ cost }: { cost: RecipeCost }) {
  const assumed = cost.lines.filter((l) => l.yield_assumed).length;
  if (assumed === 0) return null;
  const one = assumed === 1;
  return (
    <p className={`text-sm ${muted}`} data-testid="yield-assumed">
      Yield assumed 100% on {assumed} {one ? "line" : "lines"}: no trim or cooking loss is counted
      for {one ? "it" : "them"}.
    </p>
  );
}

const headCell = `px-3 py-2 text-left text-xs font-semibold ${muted}`;
// Line, Ingredient, Quantity, Price used, Cost.
const columns =
  "lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1.4fr)_minmax(0,0.9fr)_minmax(0,1.5fr)_minmax(0,0.8fr)]";

/**
 * The cost table (10, Cost table; UI-7.9–7.12): each line as written, its
 * ingredient or the picker, the converted quantity in the display unit as the
 * server sends it, the price used with product, vendor and date, and its cost.
 * Every row state is words. Choosing an ingredient writes one spelling for every
 * recipe using the name and the row and totals refresh (criterion 28); "Pin
 * product…" offers only products of the line's ingredient. Every picker is a
 * combobox, Enter chooses, and focus moves to the next line that needs one
 * (criterion 31). At 390px each line is a block and the table never scrolls
 * sideways (UI-7.18).
 */
export function CostTable({ cost, recipe }: { cost: RecipeCost; recipe: Recipe }) {
  const table = useRef<HTMLDivElement>(null);
  const pins = new Map(recipe.pins.map((p) => [p.name_norm, p]));

  /**
   * Focus the first `selector` in a row after `lineId` (the recipe line's id):
   * the next line that needs one.
   */
  const focusNext = (lineId: string, selector: string) => {
    const rows = [...(table.current?.querySelectorAll<HTMLElement>("[data-line-id]") ?? [])];
    const index = rows.findIndex((r) => r.dataset.lineId === lineId);
    for (const row of rows.slice(index + 1)) {
      const target = row.querySelector<HTMLElement>(selector);
      if (target) {
        target.focus();
        return;
      }
    }
  };

  if (cost.lines.length === 0) {
    return (
      <p className={`text-sm ${muted}`}>
        This recipe names no ingredients, so there is nothing to cost.
      </p>
    );
  }
  const posted = [postedHeader(cost.lines), sourcedPostedSentence(cost.lines)]
    .filter(Boolean)
    .join(" ");
  return (
    <div className="flex flex-col gap-2">
      {posted ? (
        <p className={`text-sm ${muted}`} data-testid="posted-header">
          {posted}
        </p>
      ) : null}
      <div
        ref={table}
        role="table"
        aria-label="Cost by line"
        className="rounded-lg border border-neutral-200 bg-white text-sm dark:border-neutral-800 dark:bg-neutral-900"
      >
        <div role="rowgroup" className="hidden lg:block">
          <div
            role="row"
            className={`grid border-b border-neutral-200 dark:border-neutral-800 ${columns}`}
          >
            <div role="columnheader" className={headCell}>
              Line
            </div>
            <div role="columnheader" className={headCell}>
              Ingredient
            </div>
            <div role="columnheader" className={headCell}>
              Quantity
            </div>
            <div role="columnheader" className={headCell}>
              Price used
            </div>
            <div role="columnheader" className={`${headCell} lg:text-right`}>
              Cost
            </div>
          </div>
        </div>
        <div role="rowgroup" className="divide-y divide-neutral-200 dark:divide-neutral-800">
          {/* Keyed by the recipe line, not the cost line: each decision and pin
              recomputes the cost, whose lines come back with new ids, and rows
              keyed by those remount and drop the keyboard focus. */}
          {cost.lines.map((line) => (
            <CostRow
              key={line.line.id}
              line={line}
              staleAfterDays={cost.stale_after_days}
              recipeId={recipe.id}
              recipePath={recipe.path}
              pin={pins.get(line.line.name_norm) ?? null}
              focusNext={focusNext}
            />
          ))}
        </div>
      </div>
      <p className={`text-xs ${muted}`} data-testid="cost-shortcuts">
        Type to search · ↑ ↓ to move · Enter chooses · Esc closes · Tab to the next line
      </p>
    </div>
  );
}

interface RowProps {
  line: CostLine;
  staleAfterDays: number;
  recipeId: string;
  recipePath: string;
  pin: RecipePin | null;
  focusNext: (lineId: string, selector: string) => void;
}

function CostRow({ line, staleAfterDays, recipeId, recipePath, pin, focusNext }: RowProps) {
  const ingredient = line.line;
  const [moving, setMoving] = useState(false);
  const mover = useRef<HTMLButtonElement>(null);
  return (
    <div
      role="row"
      className={`grid gap-x-3 gap-y-1 px-3 py-3 lg:items-start lg:py-2 ${columns}`}
      data-testid="cost-row"
      data-status={line.status}
      data-line-id={line.line.id}
    >
      {/* Line: the text as written, in monospace, like a receipt's. */}
      <div role="cell" className="min-w-0 font-mono text-xs leading-5 break-words lg:text-sm">
        {lineText(ingredient)}
      </div>
      {/* Ingredient: the resolved ingredient with its pin, or the picker for a line that needs one. */}
      <div role="cell" className="flex min-w-0 flex-col gap-1">
        {ingredient.ingredient_id && ingredient.ingredient_name ? (
          <>
            <Link
              to={`/catalog/ingredients/${ingredient.ingredient_id}`}
              className={`${tapTarget} self-start rounded-sm font-medium underline-offset-2 hover:underline ${focusRing}`}
            >
              {ingredient.ingredient_name}
            </Link>
            {line.status !== "negligible" ? (
              <>
                <PinControls
                  line={line}
                  recipeId={recipeId}
                  pin={pin}
                  ingredientId={ingredient.ingredient_id}
                  ingredientName={ingredient.ingredient_name}
                  focusNext={focusNext}
                />
                <Button
                  ref={mover}
                  variant="ghost"
                  className={`min-h-11 lg:min-h-8 self-start px-2 text-left text-xs ${muted}`}
                  aria-expanded={moving}
                  onClick={() => setMoving((open) => !open)}
                >
                  Resolve to another ingredient…
                </Button>
              </>
            ) : null}
          </>
        ) : ingredient.resolution === "recipe" ? (
          <RecipeRefCell line={line} />
        ) : line.status === "negligible" ? (
          <span className={muted}>Not costed</span>
        ) : ingredient.resolution === "unmatched" ? (
          <IngredientCell line={line} focusNext={focusNext} />
        ) : ingredient.resolution === "ignored" ? (
          <span className={muted}>Not an ingredient</span>
        ) : (
          <span className={muted}>Needs an ingredient</span>
        )}
      </div>
      {/* Quantity: converted, in the display unit the server chose (UI-3.10a). */}
      <QuantityCell line={line} />
      {/* Price used, or the words for why there is none. */}
      <PriceCell line={line} staleAfterDays={staleAfterDays} recipePath={recipePath} />
      {/* Cost: consumed, with the basket beneath. */}
      <CostCell line={line} />
      {moving && ingredient.ingredient_id ? (
        <div role="cell" aria-colspan={5} className="pt-2 lg:col-span-5">
          <MoveName
            id={`move-${ingredient.id}`}
            nameNorm={ingredient.name_norm}
            rawName={ingredient.raw_name}
            ingredientId={ingredient.ingredient_id}
            onClose={() => {
              setMoving(false);
              mover.current?.focus();
            }}
          />
        </div>
      ) : null}
    </div>
  );
}

/** "2 packs", "1–2 packs", or null with none. */
function packsText(line: CostLine): string | null {
  if (!line.packs || isZero(line.packs)) return null;
  const high =
    line.packs_high && line.packs_high !== line.packs ? `–${stripZeros(line.packs_high)}` : "";
  return `${stripZeros(line.packs)}${high} ${line.packs === "1" ? "pack" : "packs"}`;
}

/** The line's cost, "at least" when its recipe is incomplete, with the basket beneath. */
function CostCell({ line }: { line: CostLine }) {
  const packs = packsText(line);
  const floor = line.source_partial && line.consumed_cost ? "at least " : "";
  return (
    <div role="cell" className="tabular-nums lg:text-right">
      <span className="flex items-baseline justify-between gap-2 lg:block">
        <span className={`lg:hidden ${muted}`}>Cost</span>
        <span className={line.consumed_cost ? "font-medium" : muted}>
          {floor}
          {formatCostRange(line.consumed_cost, line.consumed_cost_high)}
        </span>
      </span>
      {line.basket_cost && packs ? (
        <span className={`block text-xs ${muted}`}>
          {packs} · {formatCostRange(line.basket_cost, line.basket_cost_high)}
        </span>
      ) : null}
    </div>
  );
}

function QuantityCell({ line }: { line: CostLine }) {
  return (
    <div role="cell" className="min-w-0">
      <span className="flex flex-wrap items-baseline gap-x-2 lg:block">
        <span className={`lg:hidden ${muted}`}>Quantity</span>
        <span className="tabular-nums">
          {line.quantity
            ? formatQuantity(
                line.quantity.display_qty,
                line.quantity.display_qty_high,
                line.quantity.display_unit,
              )
            : "—"}
        </span>
      </span>
      {line.yield_mode !== "auto" ? (
        <span className={`block text-xs ${muted}`}>
          {line.yield_mode === "as_purchased" ? "as purchased" : "edible"}
        </span>
      ) : null}
    </div>
  );
}

function PriceCell({
  line,
  staleAfterDays,
  recipePath,
}: {
  line: CostLine;
  staleAfterDays: number;
  recipePath: string;
}) {
  const price = line.price;
  if (fromRecipe(line) && line.status !== "negligible") {
    // From a recipe: its source, or why it couldn't be costed. No shelf price,
    // USDA value or density offer: the fix is in the recipe (issue 526).
    const costed = line.status === "priced" || line.status === "posted";
    return (
      <div role="cell" className="min-w-0">
        {costed ? (
          <SourceCell line={line} />
        ) : (
          <SourceWords
            line={line}
            recipePath={recipePath}
            conversionWords={<RowWords line={line} />}
          />
        )}
      </div>
    );
  }
  return (
    <div role="cell" className="min-w-0">
      {price ? (
        <>
          <span className="flex flex-wrap items-center gap-x-2">
            <span className={`lg:hidden ${muted}`}>Price</span>
            <span className="tabular-nums">
              {formatUnitPrice(price.display_unit_price, price.display_unit)}
            </span>
            {line.status === "posted" ? <PostedBadge /> : null}
            {price.stale ? (
              <Badge tone="warn">
                <span className="sr-only">older than {staleAfterDays} days: </span>stale
              </Badge>
            ) : null}
            {price.flyer_offer_id ? <Badge tone="neutral">this week&apos;s offer</Badge> : null}
            {price.estimate ? (
              <Badge tone="warn">
                <span className="sr-only">priced by the product&apos;s size: </span>estimate
              </Badge>
            ) : null}
          </span>
          <span className={`block text-xs ${muted}`}>
            {[
              price.product_name,
              price.vendor_name ?? price.location_name,
              price.observed_at ? formatDate(price.observed_at) : null,
            ]
              .filter(Boolean)
              .join(" · ")}
          </span>
          {line.alternative ? (
            <span className={`block text-xs ${muted}`} data-testid="priced-as">
              Priced as {line.alternative}: {line.line.ingredient_name ?? line.line.raw_name} has no
              price.
            </span>
          ) : null}
          {line.made_from ? <MadeFromWords line={line} source={line.made_from} /> : null}
        </>
      ) : (
        <RowWords line={line} />
      )}
    </div>
  );
}

/**
 * The picker in an unmapped line's Ingredient cell (10, Changing an ingredient;
 * UI-7.10): the decision writes one spelling for every recipe using the name,
 * the Notice names the count, and focus moves to the next line needing one.
 */
function IngredientCell({ line, focusNext }: { line: CostLine; focusNext: RowProps["focusNext"] }) {
  const notice = useNotice();
  const rawName = line.line.raw_name;
  const { decide, pending, messages, choice, setChoice } = useNameDecision({
    nameNorm: line.line.name_norm,
    rawName,
    onResolved: (decision) => {
      notice.show({ tone: "success", message: resolvedSentence(rawName, decision) });
      focusNext(line.line.id, "[role='combobox']");
    },
  });
  return (
    <>
      <DecisionPicker
        id={`pick-${line.line.id}`}
        hideLabel
        rawName={rawName}
        decide={decide}
        pending={pending}
        choice={choice}
        setChoice={setChoice}
      />
      {messages}
    </>
  );
}

/** Why a pin was refused, in words at the row (UI-7.11). */
function pinRefusal(e: unknown): string {
  if (isApiError(e) && e.code === "product_does_not_fulfil") {
    const of = e.details?.product_ingredient;
    const line = e.details?.line_ingredient;
    return typeof of === "string" && typeof line === "string"
      ? `${e.message} It is ${of}; the line is ${line}.`
      : e.message;
  }
  return errorMessage(e);
}

interface PinProps {
  line: CostLine;
  recipeId: string;
  pin: RecipePin | null;
  ingredientId: string;
  ingredientName: string;
  focusNext: RowProps["focusNext"];
}

/**
 * "Pin product…" on a resolved line (10, Pins): a product typeahead that offers
 * only products of the line's ingredient; a pinned line shows the product with
 * Unpin; a refused pin shows its reason at the row. After a pin, focus moves to
 * the next line's "Pin product…".
 */
function PinControls({ line, recipeId, pin, ingredientId, ingredientName, focusNext }: PinProps) {
  const setPin = useSetPin(recipeId);
  const deletePin = useDeletePin(recipeId);
  const [picking, setPicking] = useState(false);
  const [refused, setRefused] = useState<string | null>(null);
  const busy = setPin.isPending || deletePin.isPending;

  if (pin) {
    return (
      <span className="flex flex-wrap items-center gap-x-2 text-xs" data-testid="pinned">
        <span className={muted}>
          Pinned · {productTitle({ brand: pin.brand, name: pin.product_name })}
        </span>
        <Button
          variant="ghost"
          className="min-h-11 lg:min-h-8 px-2 text-xs"
          disabled={busy}
          onClick={() => {
            setRefused(null);
            deletePin.mutate(pin.name_norm, { onError: (e) => setRefused(errorMessage(e)) });
          }}
        >
          {deletePin.isPending ? "Unpinning…" : "Unpin"}
        </Button>
        {refused ? <Alert tone="error">{refused}</Alert> : null}
      </span>
    );
  }
  return (
    <div className="flex flex-col gap-1">
      {picking ? (
        <PinPicker
          id={`pin-${line.line.id}`}
          ingredientId={ingredientId}
          ingredientName={ingredientName}
          disabled={busy}
          onCancel={() => setPicking(false)}
          onPick={(product) => {
            setRefused(null);
            setPin.mutate(
              { nameNorm: line.line.name_norm, productId: product.id },
              {
                onSuccess: () => {
                  setPicking(false);
                  focusNext(line.line.id, "[data-pin]");
                },
                onError: (e) => {
                  setPicking(false);
                  setRefused(pinRefusal(e));
                },
              },
            );
          }}
        />
      ) : (
        <Button
          variant="ghost"
          data-pin
          className={`min-h-11 lg:min-h-8 self-start px-2 text-xs ${muted}`}
          disabled={busy}
          onClick={() => setPicking(true)}
        >
          {setPin.isPending ? "Pinning…" : "Pin product…"}
        </Button>
      )}
      {refused ? (
        <Alert tone="error">
          <span data-testid="pin-refused">{refused}</span>
        </Alert>
      ) : null}
    </div>
  );
}

/**
 * What an unconvertible line is missing, by the conversion's failure code, and
 * where to add it: a density, a measure named like the line's unit, the weight
 * of one bunch (issue 371) or a pack size.
 */
export function conversionFix(line: CostLine): { label: string; to: string | null } {
  const ingredient = line.line.ingredient_id
    ? `/catalog/ingredients/${line.line.ingredient_id}`
    : null;
  const at = (anchor: string) => (ingredient ? `${ingredient}#${anchor}` : null);
  switch (line.failure_code) {
    case "unknown_measure":
      return {
        label: line.line.unit_text
          ? `add a “${line.line.unit_text}” measure`
          : "add the weight of one",
        to: at("measures-heading"),
      };
    case "no_bunch_weight":
      return { label: "weigh one bunch", to: at("measures-heading") };
    case "no_pack": {
      const product = line.price?.product_id;
      return {
        label: "set the pack size",
        to: product ? `/catalog/products/${product}` : ingredient,
      };
    }
    default:
      return { label: "add density", to: at("density-heading") };
  }
}

/**
 * USDA's value for an unconvertible line, taken with one click: stored as the
 * review on Needs a bridge stores it (source usda, unconfirmed), and the
 * ingredient's other offers stay on that review. Every recipe using the
 * ingredient is recomputed, so the row and totals refresh.
 */
function UsdaOffer({ line, offer }: { line: CostLine; offer: UsdaLineOffer }) {
  const decide = useUsdaDecision();
  const notice = useNotice();
  const name = line.line.ingredient_name ?? line.line.raw_name;
  const use = () =>
    decide.mutate(
      {
        ingredientId: offer.ingredient_id,
        mark_reviewed: false,
        ...(offer.kind === "density" && offer.density_portion_id
          ? { density_portion_id: offer.density_portion_id }
          : { measures: offer.measure_label ? [offer.measure_label] : [] }),
      },
      {
        onSuccess: () =>
          notice.show({
            tone: "success",
            message: `Added USDA's ${offer.text} to ${name}. It stays unconfirmed until you check it.`,
          }),
        onError: (e) =>
          notice.show({ tone: "error", message: `Couldn't add it: ${errorMessage(e)}` }),
      },
    );
  return (
    <span className="flex flex-wrap items-center gap-x-2" data-testid="usda-offer">
      <span>USDA: {offer.text}</span>
      <Button
        variant="secondary"
        className="min-h-11 px-2 text-xs lg:min-h-8"
        disabled={decide.isPending}
        onClick={use}
      >
        {decide.isPending ? "Adding…" : "Use it"}
      </Button>
    </span>
  );
}

/** The row states, each in words (10, Row states; UI-7.9). */
function RowWords({ line }: { line: CostLine }) {
  const link = `${tapTarget} rounded-sm font-medium underline ${focusRing}`;
  switch (line.status) {
    case "unmapped":
      return <span className={muted}>Needs an ingredient</span>;
    case "unpriced":
      return (
        <span className={muted}>
          {hintText(line.hint) ?? "No price yet"} ·{" "}
          <Link to="/shop/shelf-prices" className={link}>
            Log a shelf price
          </Link>
        </span>
      );
    case "unconvertible": {
      const fix = conversionFix(line);
      return (
        <span className={`flex flex-col gap-1 ${muted}`}>
          <span>
            Can&apos;t convert yet ·{" "}
            {fix.to ? (
              <Link to={fix.to} className={link}>
                {fix.label}
              </Link>
            ) : (
              fix.label
            )}
          </span>
          {line.usda_offer ? <UsdaOffer line={line} offer={line.usda_offer} /> : null}
        </span>
      );
    }
    case "negligible":
      return <span className={muted}>Not costed</span>;
    default:
      return <span className={muted}>—</span>;
  }
}
