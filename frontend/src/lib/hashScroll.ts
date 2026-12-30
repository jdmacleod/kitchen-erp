import { useEffect, type RefObject } from "react";
import { useLocation } from "react-router";

/**
 * Scroll to a section named by the URL hash, once it is safe to.
 *
 * A section that scrolls as soon as its own data arrives lands in the wrong
 * place whenever a longer section above it is still loading: the page then grows
 * above it and carries it away, leaving the reader at the top with the section
 * they asked for thousands of pixels below.
 *
 * `ready` is "this section is on the page and nothing above it will still
 * change", which the caller computes from its own query and the queries of the
 * sections above it. Both halves matter: without its own, there is nothing to
 * scroll to and the effect will not run again when there is; without the ones
 * above, the scroll is undone a moment later. Settled counts either way — an
 * error stops a section growing just as surely as data does.
 */
export function useHashScroll(
  hash: string,
  target: RefObject<HTMLElement | null>,
  ready: boolean,
): void {
  const location = useLocation();
  useEffect(() => {
    if (!ready || location.hash !== hash) return;
    target.current?.scrollIntoView({ block: "start" });
  }, [location.hash, hash, ready, target]);
}
