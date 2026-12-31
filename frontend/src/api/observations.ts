// Price observations (shelf prices, 2A): their queries, and what a recorded or
// voided price makes out of date.

import {
  useInfiniteQuery,
  useMutation,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query";
import { qs, type Page } from "./catalog";
import { api, newIdempotencyKey } from "./client";
import type { Observation, ObservationCreateInput, ObservationFilters } from "./purchases";

export const observationKeys = {
  all: ["price-observations"] as const,
  list: (filters: ObservationFilters) => ["price-observations", "list", filters] as const,
};

export function invalidateObservations(client: QueryClient) {
  // A recorded price recosts the recipes that use it, in the same request.
  void client.invalidateQueries({ queryKey: ["recipes"] });
  void client.invalidateQueries({ queryKey: observationKeys.all });
}

export function useObservations(filters: ObservationFilters, limit = 50, enabled = true) {
  return useInfiniteQuery({
    queryKey: observationKeys.list(filters),
    queryFn: ({ pageParam }) =>
      api<Page<Observation>>(
        `/price-observations${qs({
          product_id: filters.product_id,
          vendor_location_id: filters.vendor_location_id,
          include_voided: filters.include_voided,
          limit,
          cursor: pageParam,
        })}`,
      ),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    enabled,
  });
}

export function useCreateObservation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: ObservationCreateInput) =>
      api<Observation>("/price-observations", {
        method: "POST",
        body: input,
        headers: { "Idempotency-Key": newIdempotencyKey() },
      }),
    onSuccess: () => invalidateObservations(client),
  });
}

export function useVoidObservation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, reason }: { id: string; reason: string }) =>
      api<Observation>(`/price-observations/${encodeURIComponent(id)}/void`, {
        method: "POST",
        body: { reason },
      }),
    onSuccess: () => {
      invalidateObservations(client);
      // A voided price leaves the charts, cheapest and compare too, and the
      // ingredient page's history, which is cached under its own key.
      void client.invalidateQueries({ queryKey: ["price-book"] });
      void client.invalidateQueries({ queryKey: ["price-history"] });
    },
  });
}
