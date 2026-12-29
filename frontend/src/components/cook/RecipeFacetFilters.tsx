import { useRef, useState } from "react";
import { useRecipeFacets, type RecipeFolderCount, type RecipeTagCount } from "../../api/recipes";
import { Button, focusRing } from "../ui";

/** Tags shown before "All n tags": the most used, on about two lines. */
const TAGS_SHOWN = 12;

const muted = "text-neutral-600 dark:text-neutral-400";
// A long tag or folder name wraps inside the page rather than widening it.
const fits = "min-w-0 max-w-full text-left [overflow-wrap:anywhere]";
const textButton = `inline-flex ${fits} min-h-11 items-center rounded-md px-1 underline underline-offset-2 lg:min-h-8 ${focusRing}`;

/** A choice that is on or off. Selection is neutral, never blue (08). */
function Chip({
  name,
  count,
  pressed,
  onClick,
}: {
  name: string;
  count: number;
  pressed?: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      aria-label={`${name}, ${count} ${count === 1 ? "recipe" : "recipes"}`}
      aria-pressed={pressed}
      onClick={onClick}
      className={`inline-flex min-h-11 ${fits} items-center gap-1.5 rounded-3xl border px-3 text-sm lg:min-h-8 ${focusRing} ${
        pressed
          ? "border-neutral-800 bg-neutral-800 font-medium text-white dark:border-neutral-200 dark:bg-neutral-200 dark:text-neutral-900"
          : "border-neutral-300 bg-white text-neutral-800 hover:bg-neutral-100 dark:border-neutral-700 dark:bg-neutral-900 dark:text-neutral-200 dark:hover:bg-neutral-800"
      }`}
    >
      <span className="min-w-0">{name}</span>
      <span className={`shrink-0 text-xs tabular-nums ${pressed ? "" : muted}`}>{count}</span>
    </button>
  );
}

/** Where the list is, as a trail back up, then the folders one level below. */
function FolderFilter({
  folders,
  value,
  onChange,
}: {
  folders: RecipeFolderCount[];
  value: string;
  onChange: (folder: string) => void;
}) {
  // The button pressed goes away with its level, so focus moves to the group
  // rather than being lost to the top of the page.
  const group = useRef<HTMLDivElement>(null);
  const go = (folder: string) => {
    onChange(folder);
    group.current?.focus();
  };
  const prefix = value ? `${value}/` : "";
  const below = folders.filter(
    (f) => f.path.startsWith(prefix) && !f.path.slice(prefix.length).includes("/"),
  );
  const steps = value ? value.split("/") : [];
  return (
    <div
      ref={group}
      tabIndex={-1}
      role="group"
      aria-label="Folder"
      className={`flex flex-wrap items-center gap-2 rounded-md text-sm ${focusRing}`}
    >
      {steps.length === 0 ? (
        <span className={muted}>Folders</span>
      ) : (
        <span className="flex max-w-full min-w-0 flex-wrap items-center gap-x-1">
          <button type="button" className={textButton} onClick={() => go("")}>
            All folders
          </button>
          {steps.map((name, i) => {
            const path = steps.slice(0, i + 1).join("/");
            return (
              <span key={path} className="flex max-w-full min-w-0 items-center gap-x-1">
                <span aria-hidden="true" className={muted}>
                  /
                </span>
                {path === value ? (
                  <span aria-current="true" className={`px-1 font-medium ${fits}`}>
                    {name}
                  </span>
                ) : (
                  <button type="button" className={textButton} onClick={() => go(path)}>
                    {name}
                  </button>
                )}
              </span>
            );
          })}
        </span>
      )}
      {below.map((f) => (
        <Chip
          key={f.path}
          name={f.path.slice(prefix.length)}
          count={f.count}
          onClick={() => go(f.path)}
        />
      ))}
    </div>
  );
}

function TagFilter({
  tags,
  value,
  onChange,
}: {
  tags: RecipeTagCount[];
  value: string[];
  onChange: (tags: string[]) => void;
}) {
  const [all, setAll] = useState(false);
  const top = all ? tags : tags.slice(0, TAGS_SHOWN);
  // A chosen tag is always shown, so it can be taken off again: one further down
  // the list, or one from an old address that no recipe carries now.
  const chosen = value
    .filter((tag) => !top.some((t) => t.tag === tag))
    .map((tag) => tags.find((t) => t.tag === tag) ?? { tag, count: 0 });
  return (
    <div role="group" aria-label="Tags" className="flex flex-wrap items-center gap-2 text-sm">
      <span className={muted}>Tags</span>
      {[...top, ...chosen].map((t) => {
        const on = value.includes(t.tag);
        return (
          <Chip
            key={t.tag}
            name={t.tag}
            count={t.count}
            pressed={on}
            onClick={() => onChange(on ? value.filter((v) => v !== t.tag) : [...value, t.tag])}
          />
        );
      })}
      {tags.length > TAGS_SHOWN ? (
        <button
          type="button"
          aria-expanded={all}
          className={textButton}
          onClick={() => setAll((v) => !v)}
        >
          {all ? "Fewer tags" : `All ${tags.length} tags`}
        </button>
      ) : null}
    </div>
  );
}

/**
 * The recipes list by folder and by tag (issue 469): only the folders and tags
 * the recipes use, each with how many recipes it holds. If they can't be loaded
 * that is said, with Try again; the list still works, and a filter already in the
 * address can still be removed.
 */
export function RecipeFacetFilters({
  tags,
  folder,
  onTags,
  onFolder,
}: {
  tags: string[];
  folder: string;
  onTags: (tags: string[]) => void;
  onFolder: (folder: string) => void;
}) {
  const query = useRecipeFacets();
  const facets = query.data ?? { tags: [], folders: [] };
  return (
    <>
      {query.isError ? (
        <p role="status" className="flex flex-wrap items-center gap-2 text-sm">
          Couldn&apos;t load the folders and tags to choose from.
          <Button
            variant="secondary"
            disabled={query.isFetching}
            onClick={() => void query.refetch()}
          >
            Try again
          </Button>
        </p>
      ) : null}
      {facets.folders.length > 0 || folder ? (
        <FolderFilter folders={facets.folders} value={folder} onChange={onFolder} />
      ) : null}
      {facets.tags.length > 0 || tags.length > 0 ? (
        <TagFilter tags={facets.tags} value={tags} onChange={onTags} />
      ) : null}
    </>
  );
}
