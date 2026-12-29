import { useState } from "react";
import { errorMessage } from "../../api/client";
import { linesInRecipes, useMoveName, useNameUse, type NameUse } from "../../api/recipeNames";
import {
  choiceInput,
  choiceName,
  IngredientPicker,
  needsCategory,
  type IngredientChoice,
} from "../catalog/IngredientPicker";
import { useNotice } from "../Notice";
import { Alert, Button } from "../ui";

const muted = "text-neutral-600 dark:text-neutral-400";
const SHOWN = 5;

/** "Bowl, Cake, Stew and 6 more". */
function titles(use: NameUse): string {
  const shown = use.recipes.slice(0, SHOWN).map((r) => r.title);
  const more = use.recipes.length - shown.length;
  return more > 0 ? `${shown.join(", ")} and ${more} more` : shown.join(", ");
}

/**
 * "Resolve to another ingredient…" on a cost line (10, Cost table; issue 524): what
 * will move, from the server, then the ingredient it moves to, and nothing moves
 * until the button that names it is pressed. An ingredient's own name can't move,
 * and says so. Cancel puts the panel away.
 */
export function MoveName({
  id,
  nameNorm,
  rawName,
  ingredientId,
  onClose,
}: {
  id: string;
  nameNorm: string;
  rawName: string;
  ingredientId: string;
  onClose: () => void;
}) {
  const notice = useNotice();
  const use = useNameUse(nameNorm, ingredientId);
  const move = useMoveName();
  const [choice, setChoice] = useState<IngredientChoice | null>(null);

  const confirm = () => {
    if (!choice || needsCategory(choice)) return;
    move.mutate(
      { name_norm: nameNorm, from_ingredient_id: ingredientId, ...choiceInput(choice) },
      {
        onSuccess: (done) => {
          notice.show({
            tone: "success",
            message: `Moved '${rawName}' to ${done.ingredient.name}: ${linesInRecipes(done.lines, done.recipes)}.`,
          });
          onClose();
        },
      },
    );
  };

  return (
    <div
      role="group"
      aria-label={`Resolve ${rawName} to another ingredient`}
      className="flex flex-col gap-3 rounded-md border border-neutral-200 p-3 dark:border-neutral-800"
      data-testid="move-name"
    >
      {use.isError ? (
        <Alert tone="error">{errorMessage(use.error)}</Alert>
      ) : !use.data ? (
        <p className={muted}>Loading…</p>
      ) : use.data.own_name ? (
        <p>
          ‘{rawName}’ is {use.data.ingredient.name}&apos;s own name, so it can&apos;t move. To cost
          this line from something else, change the name in the recipe&apos;s file.
        </p>
      ) : (
        <>
          <Moves use={use.data} rawName={rawName} />
          <div className="max-w-md">
            <IngredientPicker
              id={id}
              label="Move it to"
              value={choice}
              onChange={(next) => {
                move.reset();
                setChoice(next);
              }}
              disabled={move.isPending}
              freed={{ name: nameNorm, from: ingredientId }}
              // The person just opened this panel to choose one.
              // eslint-disable-next-line jsx-a11y/no-autofocus
              autoFocus
            />
          </div>
        </>
      )}
      {move.isError ? <Alert tone="error">{errorMessage(move.error)}</Alert> : null}
      <div className="flex flex-wrap gap-2">
        {use.data && !use.data.own_name ? (
          <Button disabled={!choice || needsCategory(choice) || move.isPending} onClick={confirm}>
            {move.isPending ? "Moving…" : choice ? `Move to ${choiceName(choice)}` : "Move"}
          </Button>
        ) : null}
        <Button variant="secondary" disabled={move.isPending} onClick={onClose}>
          {use.data?.own_name ? "Close" : "Cancel"}
        </Button>
      </div>
    </div>
  );
}

function Moves({ use, rawName }: { use: NameUse; rawName: string }) {
  return (
    <div className="flex flex-col gap-1">
      <p>
        ‘{rawName}’ means {use.ingredient.name}. Moving it changes{" "}
        <strong className="font-semibold">{linesInRecipes(use.lines, use.recipes.length)}</strong>:{" "}
        {titles(use)}.
      </p>
      {use.other_names.length > 0 ? (
        <p className={muted}>This includes {use.other_names.map((n) => `‘${n}’`).join(", ")}.</p>
      ) : null}
      {use.pins > 0 ? (
        <p className={muted}>
          {use.pins === 1
            ? "1 pinned product will be unpinned, unless it's of the new ingredient."
            : `${use.pins} pinned products will be unpinned, unless they're of the new ingredient.`}
        </p>
      ) : null}
    </div>
  );
}
