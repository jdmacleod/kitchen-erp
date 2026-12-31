// Purchases that may be the same receipt read twice (04, 2H; issue 602).

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { purchaseKeys, type ObservationSource, type PurchaseStatus } from "./purchases";

export interface SameReceipt {
  id: string;
  purchased_at: string;
  status: PurchaseStatus;
  source: ObservationSource;
}

// Under the purchase lists, which every purchase mutation clears, so a corrected
// store, date or total asks again, and so does removing the other purchase.
const key = (id: string) => [...purchaseKeys.purchases, "list", "same-receipt", id] as const;
const path = (id: string) => `/purchases/${encodeURIComponent(id)}`;

export function useSameReceipt(id: string) {
  return useQuery({
    queryKey: key(id),
    queryFn: () => api<{ items: SameReceipt[] }>(`${path(id)}/same-receipt`),
  });
}

/** Remember that these are two receipts; the warning doesn't name the other again. */
export function useNotTheSame(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (otherId: string) =>
      api<{ items: SameReceipt[] }>(`${path(id)}/not-the-same`, {
        method: "POST",
        body: { other_id: otherId },
      }),
    onSuccess: (left) => client.setQueryData(key(id), left),
  });
}
