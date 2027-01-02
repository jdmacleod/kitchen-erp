import { useEffect, useRef, useState, type SyntheticEvent } from "react";
import { geoErrorMessage } from "../../api/geo";
import {
  useDecideStore,
  type StoreProposal,
  type StoreProposalDecided,
} from "../../api/storeProposals";
import type { LatLon } from "../../lib/latlon";
import { filed, startingValues, storeName, toAccept } from "../../lib/newStoreForm";
import { Alert, Button } from "../ui";
import { NewStoreEvidence } from "./NewStoreEvidence";
import { NewStoreFields } from "./NewStoreFields";

/** A store of a like name right there: probably this one, so it leads. */
function AlreadyHave({
  name,
  busy,
  onMatch,
}: {
  name: string;
  busy: boolean;
  onMatch: () => void;
}) {
  return (
    <Alert tone="info" className="flex flex-wrap items-center justify-between gap-3">
      <span className="min-w-0 break-words">
        You already have <span className="font-medium">{name}</span> close by, under a similar name.
      </span>
      <Button disabled={busy} onClick={onMatch}>
        This is {name}
      </Button>
    </Alert>
  );
}

/** "Add store" and "Not a store", which asks once more: it cannot be undone. */
function Decisions({
  leads,
  busy,
  onDismiss,
}: {
  leads: boolean;
  busy: boolean;
  onDismiss: () => void;
}) {
  const [asking, setAsking] = useState(false);
  const keep = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (asking) keep.current?.focus();
  }, [asking]);
  if (asking)
    return (
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-sm">Not a store? Its receipts stay, with no store.</p>
        <Button variant="secondary" disabled={busy} onClick={onDismiss}>
          Yes, not a store
        </Button>
        <Button ref={keep} variant="secondary" onClick={() => setAsking(false)}>
          Keep it
        </Button>
      </div>
    );
  return (
    <div className="flex flex-wrap items-center gap-3">
      <Button type="submit" variant={leads ? "primary" : "secondary"} disabled={busy}>
        {busy ? "Saving…" : "Add store"}
      </Button>
      <Button variant="secondary" disabled={busy} onClick={() => setAsking(true)}>
        Not a store
      </Button>
    </div>
  );
}

/**
 * One new store, its form already filled in, beside the top of its receipt
 * (docs/spec/19, 6D). Nothing here is saved until a button says so.
 */
export function NewStoreForm({
  proposal,
  onDecided,
}: {
  proposal: StoreProposal;
  onDecided: (message: string, store?: StoreProposalDecided) => void;
}) {
  const decide = useDecideStore();
  const [form, setForm] = useState(() => startingValues(proposal));
  const [pin, setPin] = useState<LatLon | null>(
    proposal.pin && { lat: proposal.pin.lat, lon: proposal.pin.lon },
  );
  const [invalid, setInvalid] = useState<string | null>(null);
  const { id, location: known } = proposal;

  const onSubmit = (event: SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault();
    const body = toAccept(proposal, form, pin);
    if (typeof body === "string") {
      setInvalid(body);
      return;
    }
    setInvalid(null);
    decide.mutate(
      { id, action: "accept", body },
      { onSuccess: (store) => onDecided(`Store added. ${filed(proposal, store)}`, store) },
    );
  };

  return (
    <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
      {known ? (
        <AlreadyHave
          name={storeName(known)}
          busy={decide.isPending}
          onMatch={() =>
            decide.mutate(
              { id, action: "match", body: { vendor_location_id: known.id } },
              { onSuccess: (store) => onDecided(filed(proposal, store), store) },
            )
          }
        />
      ) : null}
      <div className="grid gap-6 lg:grid-cols-2">
        <NewStoreFields
          proposal={proposal}
          form={form}
          onChange={(patch) => setForm((f) => ({ ...f, ...patch }))}
        />
        <NewStoreEvidence
          proposal={proposal}
          pin={pin}
          onPin={setPin}
          disabled={decide.isPending}
        />
      </div>
      {invalid ? <Alert tone="error">{invalid}</Alert> : null}
      {decide.isError ? <Alert tone="error">{geoErrorMessage(decide.error)}</Alert> : null}
      <Decisions
        leads={known === null}
        busy={decide.isPending}
        onDismiss={() =>
          decide.mutate(
            { id, action: "dismiss" },
            { onSuccess: () => onDecided("Not added. Its receipts have no store.") },
          )
        }
      />
    </form>
  );
}
