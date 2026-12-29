import { useState } from "react";
import { purchaseErrorMessage } from "../../api/purchases";
import { useRememberBarcode, useRememberCode } from "../../api/rememberCode";
import type { BarcodeOffer } from "../../api/toIdentify";
import { Button } from "../ui";
import { heldNote, SharedCodeWarning, sharedWordings, type SharedWording } from "./RememberCode";

const rowClass =
  "mb-4 flex flex-wrap items-center gap-3 rounded-md border border-neutral-300 px-3 py-2 text-sm dark:border-neutral-700";

/** What an answered group's lines can teach the product chosen: each asked for on its own (2K). */
export interface Offer {
  product: string;
  code: { purchaseId: string; lineId: string; code: string } | null;
  barcode?: BarcodeOffer | null;
}

/** The questions after a group is answered: the store's item code, then a printed barcode. */
export function AnsweredOffers({
  offer,
  onChange,
}: {
  offer: Offer;
  onChange: (offer: Offer | null) => void;
}) {
  const { product, code, barcode } = offer;
  // Keyed by line, so the next group's question never shows the last one's "Remembered".
  return (
    <>
      {code ? (
        <CodeQuestion
          key={`code-${code.lineId}`}
          offer={code}
          product={product}
          onDone={() => onChange(barcode ? { ...offer, code: null } : null)}
        />
      ) : null}
      {barcode ? (
        <BarcodeQuestion
          key={`barcode-${barcode.line_id}`}
          offer={barcode}
          product={product}
          onDone={() => onChange(code ? { ...offer, barcode: null } : null)}
        />
      ) : null}
    </>
  );
}

/** "Remember barcode {barcode} for {product}": it is saved only on this click (issue 456). */
function BarcodeQuestion({
  offer,
  product,
  onDone,
}: {
  offer: BarcodeOffer;
  product: string;
  onDone: () => void;
}) {
  const remember = useRememberBarcode(offer.purchase_id);
  return (
    <div role="status" className={rowClass}>
      {remember.isSuccess ? (
        <span>
          Remembered barcode {offer.barcode} for {product}.
        </span>
      ) : (
        <>
          <span>This line prints a barcode, and {product} has none.</span>
          <Button
            variant="secondary"
            disabled={remember.isPending}
            onClick={() => remember.mutate(offer.line_id)}
          >
            Remember barcode {offer.barcode} for {product}
          </Button>
          {remember.isError ? (
            <span className="text-red-800 dark:text-red-300">
              {purchaseErrorMessage(remember.error)}
            </span>
          ) : null}
        </>
      )}
      <Button variant="secondary" onClick={onDone}>
        {remember.isSuccess ? "Done" : "No thanks"}
      </Button>
    </div>
  );
}

/** "Remember {code} for {product}" after a group with an item code is answered (2K). */
function CodeQuestion({
  offer,
  product,
  onDone,
}: {
  offer: NonNullable<Offer["code"]>;
  product: string;
  onDone: () => void;
}) {
  const remember = useRememberCode(offer.purchaseId);
  // Kept while "Remember anyway" is in flight, so the warning does not flicker away.
  const [confirming, setConfirming] = useState<SharedWording[] | null>(null);
  const shared = sharedWordings(remember.error) ?? (remember.isPending ? confirming : null);
  const held = heldNote(remember.data);
  const send = (sharedOk: boolean) => remember.mutate({ lineId: offer.lineId, sharedOk });
  return (
    <div role="status" className={rowClass}>
      {remember.isSuccess ? (
        <span>
          Remembered {offer.code} for {product}.{held ? ` ${held}` : ""}
        </span>
      ) : shared ? (
        <SharedCodeWarning
          code={offer.code}
          wordings={shared}
          pending={remember.isPending}
          onRemember={() => {
            setConfirming(shared);
            send(true);
          }}
          onCancel={onDone}
        />
      ) : (
        <>
          <span>This line carries the item code {offer.code}.</span>
          <Button variant="secondary" disabled={remember.isPending} onClick={() => send(false)}>
            Remember {offer.code} for {product}
          </Button>
          {remember.isError ? (
            <span className="text-red-800 dark:text-red-300">
              {purchaseErrorMessage(remember.error)}
            </span>
          ) : null}
        </>
      )}
      {shared && !remember.isSuccess ? null : (
        <Button variant="secondary" onClick={onDone}>
          {remember.isSuccess ? "Done" : "No thanks"}
        </Button>
      )}
    </div>
  );
}
