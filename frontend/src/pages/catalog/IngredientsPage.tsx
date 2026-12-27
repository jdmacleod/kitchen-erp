import { useCallback, useEffect, useRef, useState, type FormEvent, type RefObject } from "react";
import { Link, useSearchParams } from "react-router";
import {
  BRIDGE_SOURCES,
  CANONICAL_UNITS,
  PERISHABILITIES,
  addMeasure,
  catalogErrorMessage,
  isPositiveDecimal,
  isYieldPercent,
  percentToFraction,
  perishabilityHint,
  perishabilityLabel,
  useCreateIngredient,
  useIngredients,
  type BridgeSource,
  type CanonicalUnit,
  type Ingredient,
  type Perishability,
} from "../../api/catalog";
import { errorMessage } from "../../api/client";
import { useLinkSummary } from "../../api/ingredientLink";
import type { NewIngredientInput } from "../../api/newIngredient";
import {
  Badge,
  Disclosure,
  RadioGroup,
  SelectField,
  TextAreaField,
} from "../../components/catalog/fields";
import {
  NewIngredientFields,
  useNewIngredientDraft,
} from "../../components/catalog/NewIngredientFields";
import { UsdaSuggestions, type QueuedMeasure } from "../../components/catalog/UsdaSuggestions";
import { CategoryChip } from "../../components/CategoryChip";
import { type FocusOnClose } from "../../components/Dialog";
import { Drawer } from "../../components/Drawer";
import { useNotice, type NoticeData } from "../../components/Notice";
import {
  Alert,
  Button,
  Card,
  EmptyState,
  Field,
  PageHeader,
  focusRing,
  tapTarget,
} from "../../components/ui";
import { usePageTitle } from "../../lib/usePageTitle";
import { useSearchText } from "../../lib/useSearchText";

export function IngredientsPage() {
  usePageTitle("Ingredients");
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const includeInactive = params.get("inactive") === "1";
  const setParam = (key: string, value: string | null) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value) next.set(key, value);
        else next.delete(key);
        return next;
      },
      { replace: true },
    );

  // The field and ?q= stay in step (lib/useSearchText).
  const [text, setText] = useSearchText(q, (v) => setParam("q", v));

  const list = useIngredients(q, includeInactive);
  const items = list.data?.pages.flatMap((p) => p.items) ?? [];
  const [adding, setAdding] = useState(false);
  // The drawer's cleanup is a passive effect, so it runs after the row's ref
  // attaches; without this it would take focus straight back to "Add ingredient"
  // (`useModal`). Either the row or the Notice's action always takes focus.
  const returnFocus = useRef<FocusOnClose>(true);
  // Reset whenever the drawer opens: a dismissal must return focus to whatever
  // opened it, and "caller" from an earlier create would otherwise stand for the
  // rest of the page's life and leave a later Cancel or Escape focusing nothing.
  // In an effect rather than in an open handler, because ?new=1 opens the drawer
  // during render, where a ref must not be written.
  useEffect(() => {
    if (adding) returnFocus.current = true;
  }, [adding]);

  // The search palette's "Add …" action links here with ?new=1 (UI-2.9): the
  // drawer opens, and the parameter is consumed so Back does not reopen it.
  const askedToAdd = params.get("new") === "1";
  if (askedToAdd && !adding) setAdding(true);
  useEffect(() => {
    if (askedToAdd) setParam("new", null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [askedToAdd]);
  // DV14: skipped ingredients stay reachable from the list.
  const linkSummary = useLinkSummary();

  const notice = useNotice();
  // G10: focus the new row when it is in the list; otherwise the Notice links to
  // it. Whether it is in the list comes from the refetched data, and the focus
  // itself from the row's own ref, which React runs when the element is in the
  // DOM -- neither depends on the order the two arrive in.
  const [focusRowId, setFocusRowId] = useState<string | null>(null);
  const claimFocus = useCallback((element: HTMLAnchorElement | null) => {
    if (!element) return;
    element.focus();
    setFocusRowId(null);
  }, []);

  const onCreated = async (ingredient: Ingredient, message: NoticeData) => {
    returnFocus.current = "caller";
    setAdding(false);
    const { data } = await list.refetch();
    const inList = (data?.pages.flatMap((page) => page.items) ?? []).some(
      (i) => i.id === ingredient.id,
    );
    if (inList && message.tone === "success") {
      setFocusRowId(ingredient.id);
      return;
    }
    notice.show({ ...message, focusAction: true });
  };

  return (
    <>
      <PageHeader
        title="Ingredients"
        description="The things you cook with, each measured in one unit."
      >
        <Button onClick={() => setAdding(true)}>Add ingredient</Button>
      </PageHeader>
      {linkSummary.data && linkSummary.data.skipped > 0 ? (
        <p
          className="mb-4 text-sm text-neutral-700 dark:text-neutral-300"
          data-testid="link-skipped-line"
        >
          {linkSummary.data.skipped} {linkSummary.data.skipped === 1 ? "ingredient" : "ingredients"}{" "}
          skipped when linking ·{" "}
          <Link
            to="/catalog/ingredients/link"
            className={`rounded-sm font-medium underline ${focusRing}`}
          >
            Review
          </Link>
        </p>
      ) : null}

      <div className="mb-4 flex flex-col gap-3">
        <label htmlFor="ingredient-search" className="sr-only">
          Search ingredients
        </label>
        <input
          id="ingredient-search"
          type="text"
          enterKeyHint="search"
          autoComplete="off"
          maxLength={200}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Search by name"
          className={`min-h-12 w-full rounded-lg border border-neutral-300 bg-white px-4 text-base dark:border-neutral-700 dark:bg-neutral-900 ${focusRing}`}
        />
        <label className="inline-flex min-h-11 items-center gap-2 self-end text-sm lg:min-h-9">
          <input
            type="checkbox"
            checked={includeInactive}
            onChange={(e) => setParam("inactive", e.target.checked ? "1" : null)}
            className={`size-4 ${focusRing}`}
          />
          Show inactive
        </label>
      </div>

      {list.isPending ? (
        <p role="status" className="text-sm text-neutral-600 dark:text-neutral-400">
          Loading…
        </p>
      ) : list.isError ? (
        <Alert tone="error">{errorMessage(list.error)}</Alert>
      ) : items.length === 0 ? (
        q ? (
          <EmptyState
            title={`No ingredients match ‘${q}’`}
            action={
              <Button
                variant="secondary"
                onClick={() => {
                  setText("");
                  setParam("q", null);
                }}
              >
                Clear search
              </Button>
            }
          />
        ) : (
          <EmptyState
            title="Add your first ingredient"
            action={<Button onClick={() => setAdding(true)}>Add ingredient</Button>}
          >
            Ingredients are the things you cook with. Products are the packages they come in.
          </EmptyState>
        )
      ) : (
        <Card>
          <ul
            aria-label="Ingredients"
            className="divide-y divide-neutral-200 dark:divide-neutral-800"
          >
            {items.map((i) => (
              <IngredientRow
                key={i.id}
                ingredient={i}
                claimFocus={i.id === focusRowId ? claimFocus : undefined}
              />
            ))}
          </ul>
          {list.hasNextPage ? (
            <div className="mt-3">
              <Button
                variant="secondary"
                disabled={list.isFetchingNextPage}
                onClick={() => list.fetchNextPage()}
              >
                {list.isFetchingNextPage ? "Loading…" : "Load more"}
              </Button>
            </div>
          ) : null}
        </Card>
      )}

      {adding ? (
        <AddIngredientDrawer
          onClose={() => setAdding(false)}
          onCreated={onCreated}
          returnFocus={returnFocus}
        />
      ) : null}
    </>
  );
}

function IngredientRow({
  ingredient,
  claimFocus,
}: {
  ingredient: Ingredient;
  /** Present on the row the page has just created, which focuses as it mounts (G10). */
  claimFocus?: (element: HTMLAnchorElement | null) => void;
}) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-2 py-2">
      <Link
        id={`ingredient-row-${ingredient.id}`}
        ref={claimFocus}
        to={`/catalog/ingredients/${ingredient.id}`}
        className={`${tapTarget} rounded-md font-medium underline-offset-2 hover:underline ${focusRing}`}
      >
        {ingredient.name}
      </Link>
      <span className="flex flex-wrap items-center gap-2 text-xs text-neutral-600 dark:text-neutral-400">
        <CategoryChip category={ingredient.category} categoryKey={ingredient.category_key} />
        <span>{ingredient.canonical_unit}</span>
        {ingredient.density_g_per_ml ? <Badge>density</Badge> : null}
        {ingredient.measures.length > 0 ? (
          <Badge>
            {ingredient.measures.length} {ingredient.measures.length === 1 ? "measure" : "measures"}
          </Badge>
        ) : null}
        {ingredient.active ? null : <Badge tone="warn">inactive</Badge>}
      </span>
    </li>
  );
}

// --- create form ------------------------------------------------------------

const emptyForm = {
  canonical_unit: "g" as CanonicalUnit,
  density: "",
  density_source: "measured" as BridgeSource,
  yield_pct: "",
  perishability: "" as Perishability | "",
  notes: "",
};

/**
 * The create drawer (10, Ingredients). Also opened from the Cook pickers when a
 * typed name matches nothing (UI-7.16), with that name filled in.
 */
export function AddIngredientDrawer({
  onClose,
  onCreated,
  initialName = "",
  returnFocus,
}: {
  onClose: () => void;
  onCreated: (ingredient: Ingredient, notice: NoticeData) => void;
  initialName?: string;
  /**
   * Set to "caller" by a page that focuses the new row itself (G10). Absent
   * where the drawer is opened from a picker, which wants focus back on the
   * field it was opened from.
   */
  returnFocus?: RefObject<FocusOnClose>;
}) {
  const create = useCreateIngredient();
  const [form, setForm] = useState(emptyForm);
  const [queued, setQueued] = useState<QueuedMeasure[]>([]);
  const [invalid, setInvalid] = useState<string | null>(null);
  const [addingMeasures, setAddingMeasures] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  // Name, its conformed form, a standard entry and the category (issue 344, issue 345).
  const draft = useNewIngredientDraft(initialName);
  const set = <K extends keyof typeof emptyForm>(key: K, value: (typeof emptyForm)[K]) =>
    setForm((f) => ({ ...f, [key]: value }));

  const onSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (draft.problem) {
      setInvalid(draft.problem);
      return;
    }
    if (form.density.trim() && !isPositiveDecimal(form.density)) {
      setInvalid("Density must be a positive number of grams per millilitre.");
      return;
    }
    if (form.yield_pct.trim() && !isYieldPercent(form.yield_pct)) {
      setInvalid("Yield is a percentage above 0 and up to 100, such as 85.");
      return;
    }
    setInvalid(null);

    const input: NewIngredientInput = { ...draft.input(), canonical_unit: form.canonical_unit };
    if (form.density.trim()) {
      input.density_g_per_ml = form.density.trim();
      input.density_source = form.density_source;
    }
    if (form.yield_pct.trim()) input.yield_pct = percentToFraction(form.yield_pct);
    if (form.perishability) input.perishability = form.perishability;
    if (form.notes.trim()) input.notes = form.notes.trim();

    let ingredient: Ingredient;
    try {
      ingredient = await create.mutateAsync(input);
    } catch {
      return; // create.error is rendered below
    }

    // Measures accepted from a suggestion are created right after, one by one,
    // so a failure on one never loses the ingredient or the others.
    let added = 0;
    const failed: string[] = [];
    if (queued.length > 0) {
      setAddingMeasures(true);
      for (const m of queued) {
        try {
          await addMeasure(ingredient.id, {
            label: m.label,
            canonical_qty: m.canonical_qty,
            source: "usda",
          });
          added += 1;
        } catch {
          failed.push(m.label);
        }
      }
      setAddingMeasures(false);
    }
    const withMeasures = added > 0 ? ` with ${added} ${added === 1 ? "measure" : "measures"}` : "";
    const missed =
      failed.length > 0
        ? ` Could not add: ${failed.join(", ")}. Add them on the ingredient page.`
        : "";
    onCreated(ingredient, {
      tone: failed.length > 0 ? "info" : "success",
      message: `Added ${ingredient.name}${withMeasures}.${missed}`,
      action: { label: "Open it", to: `/catalog/ingredients/${ingredient.id}` },
    });
  };

  const busy = create.isPending || addingMeasures;

  const dirty =
    JSON.stringify(form) !== JSON.stringify(emptyForm) || draft.dirty || queued.length > 0;

  return (
    <Drawer
      returnFocus={returnFocus}
      title="Add ingredient"
      thing="ingredient"
      dirty={dirty}
      onClose={onClose}
      formId="add-ingredient"
      primaryLabel="Add ingredient"
      busy={busy}
      busyLabel={addingMeasures ? "Adding measures…" : "Adding…"}
    >
      <form
        id="add-ingredient"
        onSubmit={onSubmit}
        className="flex flex-col gap-4"
        aria-label="Add ingredient"
        noValidate
      >
        {invalid ? <Alert tone="error">{invalid}</Alert> : null}
        {create.isError ? <Alert tone="error">{catalogErrorMessage(create.error)}</Alert> : null}

        <NewIngredientFields draft={draft} />
        <RadioGroup
          name="new-ingredient-unit"
          legend="Canonical unit"
          options={CANONICAL_UNITS.map((u) => ({ value: u, label: u }))}
          value={form.canonical_unit}
          onChange={(v) => set("canonical_unit", v)}
          hint="Everything about this ingredient is stored in this unit."
        />

        <UsdaSuggestions
          name={draft.debounced}
          canonicalUnit={form.canonical_unit}
          queued={queued}
          onUseDensity={(density) => {
            setForm((f) => ({ ...f, density, density_source: "usda" }));
            setMoreOpen(true);
          }}
          onAddMeasure={(m) => setQueued((list) => [...list, m])}
        />
        {queued.length > 0 ? (
          <div
            className="flex flex-wrap items-center gap-2"
            role="group"
            aria-label="Measures to add"
          >
            <span className="text-sm">Measures to add:</span>
            {queued.map((m) => (
              <span
                key={m.label}
                className="inline-flex items-center gap-1 rounded-md border border-neutral-300 bg-neutral-50 px-2 py-1 text-xs dark:border-neutral-700 dark:bg-neutral-900"
              >
                {m.label} = {m.canonical_qty} g
                <button
                  type="button"
                  aria-label={`Remove ${m.label}`}
                  className={`rounded-sm px-1 hover:bg-neutral-200 dark:hover:bg-neutral-800 ${focusRing}`}
                  onClick={() => setQueued((list) => list.filter((x) => x !== m))}
                >
                  ×
                </button>
              </span>
            ))}
          </div>
        ) : null}

        <Disclosure
          summary="More: density, yield, perishability, notes"
          open={moreOpen}
          onOpenChange={setMoreOpen}
        >
          <div className="grid gap-4 sm:grid-cols-2">
            <Field
              id="new-ingredient-density"
              label="Density (g/ml)"
              inputMode="decimal"
              autoComplete="off"
              value={form.density}
              onChange={(e) => set("density", e.target.value)}
              hint="Needed to cross mass and volume. Leave blank if unknown."
            />
            <SelectField
              id="new-ingredient-density-source"
              label="Density source"
              value={form.density_source}
              onChange={(e) => set("density_source", e.target.value as BridgeSource)}
              disabled={form.density.trim() === ""}
            >
              {BRIDGE_SOURCES.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </SelectField>
            <Field
              id="new-ingredient-yield"
              label="Yield (%)"
              inputMode="decimal"
              autoComplete="off"
              placeholder="100"
              value={form.yield_pct}
              onChange={(e) => set("yield_pct", e.target.value)}
              hint="Usable share of what you buy, after trimming; 100 means no loss."
            />
            <SelectField
              id="new-ingredient-perishability"
              label="Perishability"
              hint={
                form.perishability
                  ? perishabilityHint[form.perishability]
                  : "From the standard list, or else the category."
              }
              value={form.perishability}
              onChange={(e) => set("perishability", e.target.value as Perishability | "")}
            >
              <option value="">Automatic</option>
              {PERISHABILITIES.map((p) => (
                <option key={p} value={p}>
                  {perishabilityLabel[p]}
                </option>
              ))}
            </SelectField>
          </div>
          <TextAreaField
            id="new-ingredient-notes"
            label="Notes"
            value={form.notes}
            onChange={(e) => set("notes", e.target.value)}
          />
        </Disclosure>
      </form>
    </Drawer>
  );
}
