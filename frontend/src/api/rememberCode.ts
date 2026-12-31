import { useMutation, useQueryClient } from "@tanstack/react-query";
import { invalidateProduct } from "./catalog";
import { api } from "./client";
import { invalidateObservations } from "./observations";
import { invalidatePurchases, purchaseKeys } from "./purchases";

/** A remembered code, and the waiting lines it was not applied to because they read differently. */
export interface RememberedCode {
  scheme: string;
  value: string;
  product_id: string;
  held: { purchase_id: string; line_id: string; text: string | null }[];
}

/**
 * Remember a line's code for its product at its vendor; only ever on a person's click (2K).
 * A weighed code other wording also prints is refused as `code_shared` until `sharedOk` (issue 448).
 */
export function useRememberCode(purchaseId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ lineId, sharedOk = false }: { lineId: string; sharedOk?: boolean }) =>
      api<RememberedCode>(
        `/purchases/${encodeURIComponent(purchaseId)}/lines/${encodeURIComponent(lineId)}/remember-code`,
        {
          method: "POST",
          body: { shared_ok: sharedOk },
        },
      ),
    onSuccess: () => void client.invalidateQueries({ queryKey: purchaseKeys.purchase(purchaseId) }),
  });
}

/** Remember a line's barcode for its product, at every store; only on a person's click (issue 456). */
export function useRememberBarcode(purchaseId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (lineId: string) =>
      api<{ barcode: string; product_id: string }>(
        `/purchases/${encodeURIComponent(purchaseId)}/lines/${encodeURIComponent(lineId)}/remember-barcode`,
        { method: "POST" },
      ),
    onSuccess: ({ product_id }) => {
      void client.invalidateQueries({ queryKey: purchaseKeys.purchase(purchaseId) });
      // Other waiting lines that print it are identified too, and the product shows it.
      void client.invalidateQueries({ queryKey: purchaseKeys.toIdentify });
      invalidatePurchases(client, "all");
      invalidateObservations(client);
      invalidateProduct(client, product_id);
    },
  });
}
