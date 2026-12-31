// The to-identify queue (spec 04, 2D): unmatched item lines on committed
// purchases, grouped by vendor and wording, each answered once for the group.

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import type { NamingCandidate } from "./naming";
import { invalidateObservations } from "./observations";
import { invalidatePurchases, purchaseKeys, type CodeOffer } from "./purchases";
import type { SupplyCategory } from "./supplies";

export interface ToIdentifyLine {
  line_id: string;
  purchase_id: string;
  raw_text: string | null;
  purchased_at: string;
  line_total: string | null;
  qty: string | null;
  unit: string | null;
}

export interface ToIdentifyGroup {
  /** With its search page when the household gave one (04, 2D). */
  vendor: { id: string; name: string; search_url?: string | null };
  raw_text_norm: string | null;
  line_count: number;
  lines: ToIdentifyLine[];
  /** The item code these lines carry where the vendor prints codes (2K). */
  code?: CodeOffer | null;
  /** The barcode these lines print that no product holds yet (issue 456). */
  barcode?: string | null;
  /** The name and brand the wording suggests, as bulk naming would (2I). */
  suggested_name?: string | null;
  suggested_brand?: string | null;
  /** Products the wording's ingredient already has, closest first (issue 386). */
  candidates?: NamingCandidate[];
  /** Other stores where the same wording waits. */
  elsewhere?: ToIdentifyElsewhere[];
  /** A page clipped for these lines, waiting for review: accepting it identifies them. */
  waiting_proposal?: { id: string; title: string | null } | null;
}

/** A barcode to ask about once lines are identified as a product without one (issue 456). */
export interface BarcodeOffer {
  purchase_id: string;
  line_id: string;
  barcode: string;
}

export interface ToIdentifyApplied {
  applied: number;
  barcode_offer?: BarcodeOffer | null;
}

export interface ToIdentifyElsewhere {
  vendor_id: string;
  vendor_name: string;
  line_count: number;
}

export type ToIdentifyApplyInput = {
  vendor_id: string;
  raw_text_norm: string;
  line_ids?: string[];
} & ({ product_id: string } | { ignore: true } | { supply_category: SupplyCategory });

export function useToIdentify() {
  return useQuery({
    queryKey: purchaseKeys.toIdentify,
    queryFn: () => api<{ items: ToIdentifyGroup[] }>("/to-identify"),
    select: (data) => data.items,
  });
}

export function useApplyToIdentify() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: ToIdentifyApplyInput) =>
      api<ToIdentifyApplied>("/to-identify/apply", { method: "POST", body: input }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: purchaseKeys.toIdentify });
      // "all": this applies a product to lines in purchases this hook never
      // loaded, so their cached details are stale too, not just the lists.
      invalidatePurchases(client, "all");
      invalidateObservations(client);
    },
  });
}
