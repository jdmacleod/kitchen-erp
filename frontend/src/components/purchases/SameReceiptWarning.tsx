import { useRef } from "react";
import { Link } from "react-router";
import { errorMessage } from "../../api/client";
import { purchaseStatusLabel } from "../../api/purchases";
import { useNotTheSame, useSameReceipt } from "../../api/sameReceipt";
import { formatDateTime } from "../../lib/format";
import { Alert, Button, focusRing, tapTarget } from "../ui";
import { REMOVE_PURCHASE_ID } from "./removePurchaseId";

/**
 * Another purchase at the same store with the same date and total may be this receipt,
 * photographed twice (issue 602). It warns and never blocks a commit: two trips can match.
 */
export function SameReceiptWarning({ purchaseId }: { purchaseId: string }) {
  const found = useSameReceipt(purchaseId);
  const different = useNotTheSame(purchaseId);
  const top = useRef<HTMLDivElement>(null);
  if (found.isError) {
    return (
      <p className="mb-4 text-sm text-neutral-600 dark:text-neutral-400">
        Couldn&apos;t check whether this receipt was already read.
      </p>
    );
  }
  const items = found.data?.items ?? [];
  // The wrapper stays, so focus has somewhere to go once the last one is told apart.
  return (
    <div ref={top} tabIndex={-1} className="outline-none">
      {items.length > 0 ? (
        <Alert tone="warn" className="mb-4 flex flex-col gap-3">
          <p>
            <span className="font-medium">This may be a receipt you already have.</span>{" "}
            {items.length === 1 ? "Another purchase has" : "Other purchases have"} the same store,
            date and total. Committing both counts its prices twice.
          </p>
          <ul aria-label="Purchases that match" className="flex flex-col gap-2">
            {items.map((other) => {
              const when = formatDateTime(other.purchased_at);
              return (
                <li key={other.id} className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <Link
                    to={`/shop/purchases/${other.id}`}
                    className={`${tapTarget} rounded-sm font-medium underline ${focusRing}`}
                  >
                    {when}
                  </Link>
                  <span>{purchaseStatusLabel[other.status]}</span>
                  <Button
                    variant="secondary"
                    aria-label={`Not the same receipt as ${when}`}
                    disabled={different.isPending}
                    onClick={() =>
                      different.mutate(other.id, { onSuccess: () => top.current?.focus() })
                    }
                  >
                    Not the same receipt
                  </Button>
                </li>
              );
            })}
          </ul>
          {different.isError ? <p role="alert">{errorMessage(different.error)}</p> : null}
          <div>
            <Button
              variant="secondary"
              onClick={() => {
                const remove = document.getElementById(REMOVE_PURCHASE_ID);
                remove?.scrollIntoView({ block: "center" });
                remove?.focus({ preventScroll: true });
              }}
            >
              Remove this one…
            </Button>
          </div>
        </Alert>
      ) : null}
    </div>
  );
}
