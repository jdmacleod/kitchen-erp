import { errorMessage } from "../api/client";
import { undoneMessage, useUndoMatch } from "../api/clipMatches";
import type { NoticeData } from "./Notice";
import { focusRing } from "./ui";

/** Undo on the notice that says what accepting a clipped page matched (issue 684). */
export function UndoMatch({
  proposalId,
  onDone,
}: {
  proposalId: string;
  onDone: (notice: NoticeData) => void;
}) {
  const undo = useUndoMatch();
  return (
    <button
      type="button"
      disabled={undo.isPending}
      onClick={() =>
        undo.mutate(proposalId, {
          onSuccess: (done) => onDone({ tone: "success", message: undoneMessage(done.lines) }),
          onError: (e) => onDone({ tone: "error", message: errorMessage(e) }),
        })
      }
      className={`inline-flex min-h-11 items-center rounded-sm font-medium underline lg:min-h-0 ${focusRing}`}
    >
      {undo.isPending ? "Undoing…" : "Undo the match"}
    </button>
  );
}
