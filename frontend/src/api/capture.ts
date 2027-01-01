import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { queryKeys } from "./queries";
import type { ApiToken } from "./types";

/** A phone just connected (19, 6A). The code is the only place its token appears. */
export interface ConnectedPhone {
  token: ApiToken;
  address: string;
  /** One string per row, "1" for a dark square; no margin. */
  code: string[];
}

export function useConnectPhone() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (input: { name: string; address: string }) =>
      api<ConnectedPhone>("/capture/phones", { method: "POST", body: input }),
    onSuccess: () => client.invalidateQueries({ queryKey: queryKeys.tokens }),
  });
}
