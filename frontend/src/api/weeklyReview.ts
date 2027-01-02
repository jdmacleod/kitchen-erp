import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";

/** The weekly review's questions (docs/spec/22, UI-11). */

export type QuestionKind = "identify" | "proposal" | "pack" | "recipe_name";

export interface WeeklyQuestion {
  id: string;
  kind: QuestionKind;
  /** What its own page knows it by: the vendor's id, a space and the wording; the
   * proposal's id; the product's id; or the recipe name as normalized. */
  subject: string;
  title: string;
  where: string | null;
  why: string | null;
}

export interface WeeklyReview {
  week: string;
  items: WeeklyQuestion[];
  /** How many "Ten more" could still add, and how many have faded to their own pages. */
  more: number;
  older: number;
}

const weeklyKey = ["weekly-review"] as const;

export function useWeeklyReview() {
  return useQuery({ queryKey: weeklyKey, queryFn: () => api<WeeklyReview>("/weekly-review") });
}

/** Takes an answered question off at once, then asks the server what is left. */
export function useLeaveQuestion() {
  const client = useQueryClient();
  return async (id: string) => {
    // A read from before the answer must not bring the question back.
    await client.cancelQueries({ queryKey: weeklyKey });
    client.setQueryData<WeeklyReview>(
      weeklyKey,
      (now) => now && { ...now, items: now.items.filter((q) => q.id !== id) },
    );
    void client.invalidateQueries({ queryKey: weeklyKey });
  };
}

export function useSkipQuestion() {
  return useMutation({
    mutationFn: (id: string) =>
      api(`/weekly-review/${encodeURIComponent(id)}/skip`, { method: "POST" }),
  });
}

export function useTenMore() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => api<WeeklyReview>("/weekly-review/more", { method: "POST" }),
    onSuccess: (review) => client.setQueryData(weeklyKey, review),
  });
}
