import { useState, type SubmitEvent } from "react";
import { Link } from "react-router";
import { catalogErrorMessage, type Ingredient } from "../../api/catalog";
import {
  useSetParent,
  type IngredientWithKinds,
  type RelatedIngredient,
} from "../../api/ingredientParent";
import { useHealth } from "../../api/queries";
import { useNotice } from "../Notice";
import { Alert, Button, focusRing, sectionHeading, tapTarget } from "../ui";
import { IngredientPicker, type IngredientChoice } from "./IngredientPicker";

const muted = "text-neutral-600 dark:text-neutral-400";
const quiet = "min-h-11 px-3 lg:min-h-9";

/**
 * "A kind of" on the ingredient page (10, Ingredient hub; issue 525): bourbon is a kind
 * of whiskey, so a recipe line on whiskey can use a bourbon's price when no whiskey has
 * one. One level, so an ingredient with kinds lists them and offers no parent. Shown
 * only once the Cook section is built, as "Made from" is.
 */
export function KindOf({ ingredient }: { ingredient: Ingredient }) {
  const cook = useHealth().data?.features?.includes("cook") ?? false;
  return cook ? <Section ingredient={ingredient} /> : null;
}

function IngredientLink({ to }: { to: RelatedIngredient }) {
  return (
    <Link
      to={`/catalog/ingredients/${to.id}`}
      className={`${tapTarget} rounded-sm font-medium underline ${focusRing}`}
    >
      {to.name}
    </Link>
  );
}

function Section({ ingredient }: { ingredient: IngredientWithKinds }) {
  const update = useSetParent(ingredient.id);
  const notice = useNotice();
  const [editing, setEditing] = useState(false);
  const parent = ingredient.parent ?? null;
  const kinds = ingredient.kinds ?? [];

  const save = (parentId: string | null) =>
    update.mutate(parentId, {
      onSuccess: (done) => {
        setEditing(false);
        const n = done.recomputed ?? 0;
        const failed = done.recompute_failed ?? 0;
        notice.show({
          tone: failed > 0 ? "info" : "success",
          message:
            `${parentId ? "Saved" : "Removed"}. ${n} ${n === 1 ? "recipe" : "recipes"} recomputed` +
            (failed > 0 ? `, ${failed} couldn't be; run kerp recompute-costs.` : "."),
        });
      },
    });

  return (
    <section
      aria-labelledby="kind-of-heading"
      className="flex flex-col gap-2"
      data-testid="kind-of"
    >
      <h2 id="kind-of-heading" className={sectionHeading}>
        {kinds.length > 0 ? `Kinds of ${ingredient.name}` : "A kind of"}
      </h2>
      {kinds.length > 0 ? (
        <>
          <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
            {kinds.map((k) => (
              <li key={k.id}>
                <IngredientLink to={k} />
              </li>
            ))}
          </ul>
          <p className={`text-sm ${muted}`}>
            Recipe lines use their prices when no {ingredient.name} product has one.
          </p>
        </>
      ) : editing ? (
        <ParentForm
          ingredient={ingredient}
          pending={update.isPending}
          onSave={save}
          onCancel={() => {
            update.reset();
            setEditing(false);
          }}
        />
      ) : parent ? (
        <>
          <p className="text-sm">
            <IngredientLink to={parent} />
          </p>
          <p className={`text-sm ${muted}`}>
            Recipe lines that say {parent.name} can use {ingredient.name} prices when no{" "}
            {parent.name} product has one.
          </p>
          <div className="flex flex-wrap gap-2">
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
            If this is a kind of a broader ingredient, as bourbon is of whiskey, recipes that name
            the broader one can use its prices.
          </p>
          <Button
            variant="secondary"
            className={`${quiet} self-start`}
            onClick={() => setEditing(true)}
          >
            Say what it&apos;s a kind of
          </Button>
        </>
      )}
      {update.isError ? <Alert tone="error">{catalogErrorMessage(update.error)}</Alert> : null}
    </section>
  );
}

function ParentForm({
  ingredient,
  pending,
  onSave,
  onCancel,
}: {
  ingredient: IngredientWithKinds;
  pending: boolean;
  onSave: (parentId: string) => void;
  onCancel: () => void;
}) {
  const [choice, setChoice] = useState<IngredientChoice | null>(null);
  const picked = choice?.kind === "existing" ? choice.ingredient : null;
  const now = ingredient.parent;

  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (picked) onSave(picked.id);
  };

  return (
    <form
      onSubmit={submit}
      aria-label={`What ${ingredient.name} is a kind of`}
      className="flex flex-col gap-3"
    >
      <IngredientPicker
        id="kind-of-parent"
        label={now ? `Broader ingredient (now ${now.name})` : "Broader ingredient"}
        value={choice}
        onChange={setChoice}
        allowCreate={false}
        disabled={pending}
      />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={!picked || pending}>
          {pending ? "Saving…" : "Save"}
        </Button>
        <Button variant="secondary" disabled={pending} onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
