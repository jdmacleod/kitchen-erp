import { useEffect, useRef, useState, type SubmitEvent } from "react";
import { Link, useLocation } from "react-router";
import { catalogErrorMessage, unitLabel, type Ingredient } from "../../api/catalog";
import {
  useSetMadeFrom,
  type IngredientMadeFrom,
  type MadeFrom as Source,
  type MadeFromInput,
} from "../../api/madeFrom";
import { useHealth } from "../../api/queries";
import { stripZeros } from "../../lib/decimal";
import { useNotice } from "../Notice";
import { Alert, Button, Field, focusRing, sectionHeading, tapTarget } from "../ui";
import { Badge } from "./fields";
import { IngredientPicker, type IngredientChoice } from "./IngredientPicker";
import { UnitSelect } from "./UnitSelect";

const muted = "text-neutral-600 dark:text-neutral-400";
const quiet = "min-h-11 px-3 lg:min-h-9";

/** "1 lime gives 30 ml". */
export function yieldWords(source: Source): string {
  return `1 ${source.ingredient_name} gives ${stripZeros(source.qty)} ${unitLabel(source.unit)}`;
}

/**
 * "Made from" on the ingredient page (10, Ingredient hub; issue 524): what one of a
 * fruit gives of its juice, so a recipe line on the juice costs from the fruit when
 * the juice has no price. It is an estimate, and counted as one, until confirmed.
 * Shown only once the Cook section is built, as "Made by recipe" is.
 */
export function MadeFrom({ ingredient }: { ingredient: Ingredient }) {
  const cook = useHealth().data?.features?.includes("cook") ?? false;
  return cook ? <Section ingredient={ingredient} /> : null;
}

function Section({ ingredient }: { ingredient: IngredientMadeFrom }) {
  const update = useSetMadeFrom(ingredient.id);
  const notice = useNotice();
  const [editing, setEditing] = useState(false);
  const source = ingredient.made_from ?? null;

  // A recipe's cost line links here to confirm an estimate; the page loads first.
  const { hash } = useLocation();
  const section = useRef<HTMLElement>(null);
  useEffect(() => {
    if (hash === "#made-from-heading") section.current?.scrollIntoView({ block: "start" });
  }, [hash]);

  const save = (input: MadeFromInput | null) =>
    update.mutate(input, {
      onSuccess: (done) => {
        setEditing(false);
        const n = done.recomputed ?? 0;
        const failed = done.recompute_failed ?? 0;
        notice.show({
          tone: failed > 0 ? "info" : "success",
          message:
            `${input ? "Saved" : "Removed"}. ${n} ${n === 1 ? "recipe" : "recipes"} recomputed` +
            (failed > 0 ? `, ${failed} couldn't be; run kerp recompute-costs.` : "."),
        });
      },
    });

  return (
    <section
      ref={section}
      aria-labelledby="made-from-heading"
      className="flex flex-col gap-2"
      data-testid="made-from"
    >
      <h2 id="made-from-heading" className={sectionHeading}>
        Made from
      </h2>
      {editing ? (
        <MadeFromForm
          ingredient={ingredient}
          pending={update.isPending}
          onSave={save}
          onCancel={() => {
            update.reset();
            setEditing(false);
          }}
        />
      ) : source ? (
        <>
          <p className="flex flex-wrap items-center gap-x-2 text-sm">
            <Link
              to={`/catalog/ingredients/${source.ingredient_id}`}
              className={`${tapTarget} rounded-sm font-medium underline ${focusRing}`}
            >
              {source.ingredient_name}
            </Link>
            <span>{yieldWords(source)}</span>
            {source.confirmed ? null : <Badge tone="warn">estimate</Badge>}
          </p>
          <p className={`text-sm ${muted}`}>
            Recipe lines cost from {source.ingredient_name} when {ingredient.name} has no price.
          </p>
          <div className="flex flex-wrap gap-2">
            {source.confirmed ? null : (
              <Button
                variant="secondary"
                className={quiet}
                disabled={update.isPending}
                onClick={() =>
                  save({
                    ingredient_id: source.ingredient_id,
                    qty: source.qty,
                    unit: source.unit,
                    confirmed: true,
                  })
                }
              >
                Confirm
              </Button>
            )}
            <Button
              variant="ghost"
              className={quiet}
              disabled={update.isPending}
              onClick={() => setEditing(true)}
            >
              Change
            </Button>
            <Button
              variant="ghost"
              className={quiet}
              disabled={update.isPending}
              onClick={() => save(null)}
            >
              Remove
            </Button>
          </div>
        </>
      ) : (
        <>
          <p className={`text-sm ${muted}`}>
            Juice bought as fruit can cost from the fruit when it has no price of its own.
          </p>
          <Button
            variant="secondary"
            className={`${quiet} self-start`}
            onClick={() => setEditing(true)}
          >
            Say what it&apos;s made from
          </Button>
        </>
      )}
      {update.isError ? <Alert tone="error">{catalogErrorMessage(update.error)}</Alert> : null}
    </section>
  );
}

/** What was picked, else what is already set. */
function sourceOf(choice: IngredientChoice | null, now: Source | null) {
  if (choice?.kind === "existing") return choice.ingredient;
  return now && { id: now.ingredient_id, name: now.ingredient_name };
}

function MadeFromForm({
  ingredient,
  pending,
  onSave,
  onCancel,
}: {
  ingredient: IngredientMadeFrom;
  pending: boolean;
  onSave: (input: MadeFromInput) => void;
  onCancel: () => void;
}) {
  const now = ingredient.made_from ?? null;
  // The source already set stays until another is picked: its summary isn't loaded here.
  const [choice, setChoice] = useState<IngredientChoice | null>(null);
  const [qty, setQty] = useState(now ? stripZeros(now.qty) : "");
  const [unit, setUnit] = useState(now?.unit ?? ingredient.canonical_unit);
  const source = sourceOf(choice, now);
  const amount = qty.trim();
  const ready = source !== null && /^\d*\.?\d+$/.test(amount) && unit !== "";

  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (ready) onSave({ ingredient_id: source.id, qty: amount, unit, confirmed: false });
  };

  return (
    <form
      onSubmit={submit}
      aria-label={`What ${ingredient.name} is made from`}
      className="flex flex-col gap-3"
    >
      <IngredientPicker
        id="made-from-source"
        label={now ? `Made from (now ${now.ingredient_name})` : "Made from"}
        value={choice}
        onChange={setChoice}
        allowCreate={false}
        disabled={pending}
      />
      <div className="grid grid-cols-2 gap-3">
        <Field
          id="made-from-qty"
          label={`1 ${source?.name ?? "of it"} gives`}
          inputMode="decimal"
          autoComplete="off"
          value={qty}
          onChange={(e) => setQty(e.target.value)}
        />
        <UnitSelect
          id="made-from-unit"
          label="Unit"
          value={unit}
          onChange={setUnit}
          dimensions={["mass", "volume"]}
          emptyLabel={null}
        />
      </div>
      <p className={`text-sm ${muted}`}>It counts as an estimate until you confirm it.</p>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={!ready || pending}>
          {pending ? "Saving…" : "Save"}
        </Button>
        <Button variant="secondary" disabled={pending} onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
