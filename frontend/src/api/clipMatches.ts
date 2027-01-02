// Receipt lines matched by a page clipped for them, and taking that back (04, 2D; issue 684).

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { catalogKeys } from "./catalog";
import { api } from "./client";
import { inboxKey } from "./inbox";
import { invalidateObservations } from "./observations";
import { proposalKeys } from "./proposals";
import { invalidatePurchases, purchaseKeys } from "./purchases";

export interface ClipMatch {
  proposal_id: string;
  vendor_name: string;
  raw_text_norm: string;
  lines: number;
}

const matchesKey = ["clip-matches"] as const;

export function useClipMatches(productId: string) {
  return useQuery({
    queryKey: [...matchesKey, productId],
    queryFn: () =>
      api<{ items: ClipMatch[] }>(`/products/${encodeURIComponent(productId)}/clip-matches`),
    select: (data) => data.items,
  });
}

/** Returns the lines to To identify, voids their prices and forgets the wording. */
export function useUndoMatch() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (proposalId: string) =>
      api<{ lines: number }>(`/product-proposals/${encodeURIComponent(proposalId)}/undo-match`, {
        method: "POST",
      }),
    // Also after a refusal: it was undone elsewhere, so what is shown here is old.
    onSettled: () => {
      void client.invalidateQueries({ queryKey: matchesKey });
      void client.invalidateQueries({ queryKey: proposalKeys.all });
      void client.invalidateQueries({ queryKey: purchaseKeys.toIdentify });
      void client.invalidateQueries({ queryKey: inboxKey });
      void client.invalidateQueries({ queryKey: catalogKeys.products });
      invalidatePurchases(client, "all");
      invalidateObservations(client);
    },
  });
}

export function undoneMessage(lines: number): string {
  if (lines === 0) return "Undone. The wording is forgotten.";
  return lines === 1
    ? "Undone. 1 line is back in To identify."
    : `Undone. ${lines} lines are back in To identify.`;
}
