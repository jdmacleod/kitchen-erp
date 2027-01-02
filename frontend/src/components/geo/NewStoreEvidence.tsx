import { useState } from "react";
import { Link } from "react-router";
import type { StoreProposal } from "../../api/storeProposals";
import type { LatLon } from "../../lib/latlon";
import { SOURCES } from "../../lib/newStoreForm";
import { hintClass } from "../catalog/fields";
import { ReceiptImage } from "../purchases/ReceiptImage";
import { Alert, focusRing } from "../ui";
import { DraftPointControl } from "./DraftPointControl";
import { LazyMapView } from "./LazyMapView";

function ReceiptTop({ receipt }: { receipt: StoreProposal["receipts"][number] }) {
  return (
    <div className="flex flex-col gap-1">
      {/* The store prints its name and address at the top. */}
      <div className="max-h-72 overflow-hidden rounded-md border border-neutral-200 dark:border-neutral-800">
        <ReceiptImage
          documentId={receipt.document_id}
          alt="The top of the receipt"
          width={640}
          className="w-full"
          link={{ label: "Open the whole receipt image" }}
        />
      </div>
      {receipt.purchase_id ? (
        <Link
          to={`/shop/purchases/${receipt.purchase_id}`}
          className={`inline-flex min-h-11 items-center self-start rounded-sm text-sm underline lg:min-h-0 ${focusRing}`}
        >
          Review this receipt
        </Link>
      ) : null}
    </div>
  );
}

/** What to check the form against: the top of the receipt, and the pin. */
export function NewStoreEvidence({
  proposal,
  pin,
  onPin,
  disabled,
}: {
  proposal: StoreProposal;
  pin: LatLon | null;
  onPin: (pin: LatLon | null) => void;
  disabled: boolean;
}) {
  const [mapError, setMapError] = useState<string | null>(null);
  const [centerOn, setCenterOn] = useState<LatLon | null>(null);
  // Coming back to a store shows the pin as it was left.
  const [start] = useState(pin);
  const given = proposal.pin;
  const receipt = proposal.receipts.at(0);
  const unmoved = given !== null && pin?.lat === given.lat && pin.lon === given.lon;
  return (
    <div className="flex min-w-0 flex-col gap-4">
      {receipt ? <ReceiptTop receipt={receipt} /> : null}
      <LazyMapView
        label="Where the store is"
        className="h-64 overflow-hidden rounded-md border border-neutral-200 dark:border-neutral-800"
        pins={[]}
        placing
        draft={pin}
        initialView={start && { ...start, zoom: 16 }}
        centerOn={centerOn}
        onMapClick={(lat, lon) => {
          onPin({ lat, lon });
          setCenterOn(null);
        }}
        onMapError={setMapError}
      />
      {mapError ? (
        <Alert tone="error" className="wrap-anywhere">
          {mapError}
        </Alert>
      ) : null}
      {unmoved ? <p className={hintClass}>{SOURCES[given.source]}</p> : null}
      <DraftPointControl
        draft={pin}
        onPoint={(point) => {
          onPin(point);
          setCenterOn(point); // typed or located, so it may be out of view
        }}
        disabled={disabled}
      />
    </div>
  );
}
