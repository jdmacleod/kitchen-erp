import { useEffect, useRef } from "react";
import type { Purchase } from "../../api/purchases";
import { READY, type CommitProblem } from "../../lib/commitProblem";
import { formatMoney } from "../../lib/decimal";
import { Dialog, type FocusOnClose } from "../Dialog";
import { Alert, Button, sectionHeading } from "../ui";

/** Said first, so a finished receipt reads as finished (issue 676). */
export function ReadyToCommit({ purchase }: { purchase: Purchase }) {
  return (
    <Alert tone="success">
      <span className="font-medium">{READY}</span> The lines match the receipt's total of{" "}
      {formatMoney(purchase.total)}, and every item has a product.
    </Alert>
  );
}

interface CommitDialogProps {
  open: boolean;
  problem: CommitProblem | null;
  /** What committing does to the price book. */
  effect: string;
  pending: boolean;
  onCommit: () => void;
  onClose: () => void;
  /** Close, and bring the panel that deals with the problem into view. */
  onGoTo: (panel: string) => void;
}

/**
 * Asked only when something is left to settle (issue 700). The shared Dialog: focus
 * stays inside, Escape or the scrim cancels, and focus returns to Commit purchase (314).
 */
export function CommitDialog(props: CommitDialogProps) {
  const { open, problem, effect, pending, onCommit, onClose, onGoTo } = props;
  const commitButton = useRef<HTMLButtonElement>(null);
  const returnFocus = useRef<FocusOnClose>(true);
  useEffect(() => {
    if (open) returnFocus.current = true;
  }, [open]);
  return (
    <Dialog
      open={open}
      onClose={onClose}
      labelledBy="commit-dialog-title"
      placement="sheet"
      initialFocus={commitButton}
      returnFocus={returnFocus}
      className="p-5"
    >
      <h2 id="commit-dialog-title" className={sectionHeading}>
        Commit this purchase?
      </h2>
      {problem ? (
        <Alert tone="warn" className="mt-2">
          <span className="block">{problem.words}</span>
          <Button
            variant="secondary"
            className="mt-2"
            disabled={pending}
            onClick={() => {
              returnFocus.current = "caller"; // the page focuses the panel
              onGoTo(problem.goTo.panel);
            }}
          >
            {problem.goTo.label}
          </Button>
        </Alert>
      ) : null}
      <p className="mt-1 text-sm text-neutral-700 dark:text-neutral-300">{effect}</p>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button ref={commitButton} disabled={pending} onClick={onCommit}>
          {pending ? "Committing…" : problem ? "Commit anyway" : "Commit"}
        </Button>
        <Button variant="secondary" onClick={onClose}>
          Cancel
        </Button>
      </div>
    </Dialog>
  );
}
