import { Link } from "react-router";
import type { MadeFrom } from "../../api/madeFrom";
import type { CostLine } from "../../api/recipeCosts";
import { yieldWords } from "../catalog/MadeFrom";
import { focusRing, tapTarget } from "../ui";

const muted = "text-neutral-600 dark:text-neutral-400";

/** "Costed from lime: 1 lime gives 30 ml, an estimate to confirm" (issue 524). */
export function MadeFromWords({ line, source }: { line: CostLine; source: MadeFrom }) {
  return (
    <span className={`block text-xs ${muted}`} data-testid="made-from">
      Costed from {source.ingredient_name}: {yieldWords(source)}
      {source.confirmed ? (
        "."
      ) : (
        <>
          ,{" "}
          <Link
            to={`/catalog/ingredients/${line.line.ingredient_id}#made-from-heading`}
            className={`${tapTarget} rounded-sm underline ${focusRing}`}
          >
            an estimate to confirm
          </Link>
          .
        </>
      )}
    </span>
  );
}
