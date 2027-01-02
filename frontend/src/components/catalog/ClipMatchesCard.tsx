import { errorMessage } from "../../api/client";
import { undoneMessage, useClipMatches, useUndoMatch, type ClipMatch } from "../../api/clipMatches";
import { LoadFailed } from "../LoadFailed";
import { useNotice } from "../Notice";
import { Alert, Button, Card, sectionHeading } from "../ui";

/** Receipt lines that are this product because a page was clipped for them, each with a
 * way to take it back (04, 2D; issue 684). Nothing when there are none. */
export function ClipMatchesCard({ productId }: { productId: string }) {
  const matches = useClipMatches(productId);
  if (matches.isError)
    return <LoadFailed query={matches} what="the lines matched from clipped pages" />;
  if (!matches.data || matches.data.length === 0) return null;
  return (
    <Card>
      <h2 className={`${sectionHeading} mb-1`}>Matched from a clipped page</h2>
      <p className="mb-3 text-sm text-neutral-600 dark:text-neutral-400">
        Undo returns the lines to To identify, removes their prices and forgets the wording. The
        product stays.
      </p>
      <ul className="flex flex-col gap-2">
        {matches.data.map((m) => (
          <MatchRow key={m.proposal_id} match={m} />
        ))}
      </ul>
    </Card>
  );
}

function MatchRow({ match }: { match: ClipMatch }) {
  const undo = useUndoMatch();
  const notice = useNotice();
  return (
    <li className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <span>
          <span className="font-mono">{match.raw_text_norm}</span> at {match.vendor_name} (
          {match.lines === 1 ? "1 line" : match.lines ? `${match.lines} lines` : "no lines now"})
        </span>
        <Button
          variant="secondary"
          disabled={undo.isPending}
          aria-label={`Undo matching ${match.raw_text_norm}`}
          onClick={() =>
            undo.mutate(match.proposal_id, {
              onSuccess: (done) =>
                notice.show({ tone: "success", message: undoneMessage(done.lines) }),
            })
          }
        >
          {undo.isPending ? "Undoing…" : "Undo"}
        </Button>
      </div>
      {undo.isError ? <Alert tone="error">{errorMessage(undo.error)}</Alert> : null}
    </li>
  );
}
