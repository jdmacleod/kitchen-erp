// New stores a phone reported, and what a person decides (docs/spec/19, 6D).
// Nothing becomes a vendor or a location until a person accepts it here.

import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { geoKeys, type VendorKind } from "./geo";
import { inboxKey } from "./inbox";
import { ingestKeys } from "./ingest";
import { purchaseKeys } from "./purchases";
import type { ListResponse } from "./types";

/** Where a proposed value came from; "phone" is where the receipt was scanned. */
export type ProposedSource = "person" | "receipt" | "map" | "osm" | "phone" | "default";

export type ProposedField =
  "name" | "address" | "phone" | "store_number" | "kind" | "opening_hours" | "website";

export interface StoreProposal {
  id: string;
  created_at: string;
  /** Printed or mapped text: untrusted, and only ever shown as plain text. */
  fields: Partial<Record<ProposedField, { value: string; source: ProposedSource }>>;
  /** Null when the phone had no position: the person places the pin. */
  pin: { lat: string; lon: string; source: ProposedSource } | null;
  /** A vendor of a like name: this may be a new branch of it. */
  vendor: { id: string; name: string } | null;
  /** A store of a like name right there: probably this one. */
  location: { id: string; vendor_name: string; location_name: string } | null;
  receipts: { document_id: string; purchase_id: string | null; at: string }[];
}

export interface StoreProposalAccept {
  vendor_id?: string;
  vendor_name?: string;
  kind?: VendorKind;
  website?: string;
  location_name: string;
  lat: string;
  lon: string;
  address?: string;
  phone?: string;
  opening_hours?: string;
  store_number?: string;
}

export interface StoreProposalDecided {
  vendor_id: string;
  vendor_name: string;
  location_id: string;
  location_name: string;
}

const key = ["store-proposals"] as const;

export function useStoreProposals() {
  return useQuery({
    queryKey: key,
    queryFn: () => api<ListResponse<StoreProposal>>("/store-proposals"),
    select: (data) => data.items,
  });
}

function afterDecision(client: QueryClient) {
  for (const queryKey of [
    key,
    inboxKey,
    geoKeys.vendors,
    geoKeys.locations,
    purchaseKeys.purchases,
    ingestKeys.jobs,
  ])
    void client.invalidateQueries({ queryKey });
}

export type StoreDecision =
  | { id: string; action: "accept"; body: StoreProposalAccept }
  | { id: string; action: "match"; body: { vendor_location_id: string } }
  | { id: string; action: "dismiss"; body?: undefined };

/** One decision. It answers with the store the receipts went to, or nothing. */
export function useDecideStore() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, action, body }: StoreDecision) =>
      api<StoreProposalDecided | undefined>(
        `/store-proposals/${encodeURIComponent(id)}/${action}`,
        { method: "POST", body },
      ),
    onSuccess: () => afterDecision(client),
  });
}
