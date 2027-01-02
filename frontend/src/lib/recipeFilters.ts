// The recipes list's filters as its address holds them, and in words (UI-7.3, UI-7.5).

import type { Completeness } from "../api/recipes";

export type StatusFilter = "all" | "parse_error" | "missing";
export type CompletenessFilter = "all" | Completeness;

const STATUS_WORDS: Record<Exclude<StatusFilter, "all">, string> = {
  parse_error: "that can't be read",
  missing: "that are missing",
};
const COMPLETENESS_WORDS: Record<Completeness, string> = {
  complete: "with a complete cost",
  incomplete: "with an incomplete cost",
};

export function parseStatus(value: string | null): StatusFilter {
  return value === "parse_error" || value === "missing" ? value : "all";
}
export function parseCompleteness(value: string | null): CompletenessFilter {
  return value === "complete" || value === "incomplete" ? value : "all";
}

/** Every filter's key in the address, for Clear filters. */
export const FILTER_KEYS = ["q", "status", "completeness", "tag", "folder"];

export interface RecipeFilterValues {
  q: string;
  status: StatusFilter;
  completeness: CompletenessFilter;
  tags: string[];
  folder: string;
}

export function readFilters(params: URLSearchParams): RecipeFilterValues {
  return {
    q: params.get("q") ?? "",
    status: parseStatus(params.get("status")),
    completeness: parseCompleteness(params.get("completeness")),
    tags: [...new Set(params.getAll("tag").filter(Boolean))],
    folder: (params.get("folder") ?? "").replace(/^\/+|\/+$/g, ""),
  };
}

export function isFiltered(f: RecipeFilterValues): boolean {
  return (
    f.q !== "" ||
    f.status !== "all" ||
    f.completeness !== "all" ||
    f.tags.length > 0 ||
    f.folder !== ""
  );
}

/** How many filters besides the search are on, for the Filters button on a phone. */
export function filtersOn(f: RecipeFilterValues): number {
  return (
    f.tags.length +
    [f.folder !== "", f.status !== "all", f.completeness !== "all"].filter(Boolean).length
  );
}

/** "No recipes match ‘soup’ tagged quick and vegetarian in mains that can't be read" (10, States). */
export function filteredEmptyTitle(f: RecipeFilterValues): string {
  const parts = [
    f.q ? `match ‘${f.q}’` : null,
    f.tags.length > 0 ? `tagged ${f.tags.join(" and ")}` : null,
    f.folder ? `in ${f.folder}` : null,
    f.status !== "all" ? STATUS_WORDS[f.status] : null,
    f.completeness !== "all" ? COMPLETENESS_WORDS[f.completeness] : null,
  ].filter((p): p is string => p !== null);
  return `No recipes ${parts.join(" ")}`;
}
