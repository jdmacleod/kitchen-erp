// The trial of receipts that file themselves (22, 2Z).

import { useQuery } from "@tanstack/react-query";
import { api } from "./client";
import { purchaseKeys } from "./purchases";

export type FilingCondition = "store" | "date" | "total" | "flags" | "twin";

export interface FilingTrial {
  target: number;
  in_a_row: number;
  checked: number;
  met: number;
  waiting: number;
  amounts_changed: number;
  phone_only: number;
  wrong: { purchase_id: string; differed: ("store" | "date" | "total")[]; decided_at: string }[];
  missed: Partial<Record<FilingCondition, number>>;
}

// Under the purchase lists, which every commit and removal clears.
const key = [...purchaseKeys.purchases, "list", "filing-trial"] as const;

export function useFilingTrial() {
  return useQuery({ queryKey: key, queryFn: () => api<FilingTrial>("/receipt-filing/trial") });
}
