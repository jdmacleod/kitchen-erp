import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, Outlet, useLocation } from "react-router";
import { useCurrentUser } from "../auth/context";
import { ShelfPriceDrawer, type ShelfPriceState } from "../pages/purchases/ShelfPricePage";
import { CaptureSheet } from "./CaptureSheet";
import { ChromeContext, type Chrome } from "./chrome";
import { Nav } from "./Nav";
import { NewVersionNotice } from "./NewVersionNotice";
import { NoticeProvider } from "./Notice";
import { PageErrorBoundary } from "./PageErrorBoundary";
import { SearchPalette } from "./SearchPalette";
import { MoreSheet, TabBar } from "./TabBar";
import { focusRing } from "./ui";

const chromeButton =
  "inline-flex min-h-10 items-center gap-2 rounded-md px-3 text-sm font-medium text-neutral-800 hover:bg-neutral-200 dark:text-neutral-200 dark:hover:bg-neutral-800";
const captureButton =
  "inline-flex min-h-10 items-center rounded-md bg-blue-600 px-3 text-sm font-medium text-white hover:bg-blue-700";
// The shortcut as this platform writes it.
const shortcut =
  typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘K" : "Ctrl K";

/** The signed-in person's initials, for the phone header's avatar. */
function initials(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  return words
    .slice(0, 2)
    .map((w) => w[0].toUpperCase())
    .join("");
}

type Overlay = "search" | "capture" | "more" | "shelf" | null;

/**
 * Task screens: below lg they take the whole screen, with their own back button
 * and a footer in the thumb zone, so the header and tab bar step aside (10, Phone:
 * shelf price).
 */
const TASK_PATHS = new Set(["/review", "/shop/shelf-prices"]);
/**
 * Product review is a task screen too (10, PD17): Reject and Accept own the thumb
 * zone. So is a trip's stop (10, At the store): "Done here" is anchored there.
 */
const STOP_PATH = /^\/plan\/trips\/[^/]+\/stop\/[^/]+$/;
const isTaskPath = (pathname: string) =>
  TASK_PATHS.has(pathname) ||
  pathname.startsWith("/catalog/products/review/") ||
  STOP_PATH.test(pathname);

/**
 * Authenticated layout. At lg (1024px) and wider: a fixed sidebar. Below lg
 * (G19): a slim header with the wordmark and avatar, and the bottom tab bar.
 * Only the shell changes at lg; pages keep their own breakpoints (09).
 */
export function AppShell() {
  const user = useCurrentUser();
  const location = useLocation();
  const task = isTaskPath(location.pathname);
  // One overlay at a time: opening one replaces whichever is up. Each remembers
  // the history entry it was opened on, so any navigation (a link, Back,
  // Forward) closes it without an effect. The shelf-price drawer is the
  // exception: it can hold typed input, and only its own discard guard may
  // throw that away (D5), so it stays open across a navigation.
  const [opened, setOpened] = useState<{ overlay: Overlay; on: string }>({ overlay: null, on: "" });
  const overlay = opened.overlay === "shelf" || opened.on === location.key ? opened.overlay : null;
  // A ref, so the memoised chrome and the ⌘K listener open on the current entry.
  const entry = useRef(location.key);
  useEffect(() => {
    entry.current = location.key;
  }, [location.key]);
  const setOverlay = useCallback(
    (next: Overlay) => setOpened({ overlay: next, on: entry.current }),
    [],
  );
  const close = () => setOverlay(null);
  // What Capture handed the desktop shelf-price drawer (G14).
  const [shelfArrival, setShelfArrival] = useState<ShelfPriceState>({});
  const [wide, setWide] = useState(false);
  const chrome = useMemo<Chrome>(
    () => ({
      openCapture: () => setOverlay("capture"),
      openSearch: () => setOverlay("search"),
      setWide,
    }),
    [setOverlay],
  );

  // ⌘K / Ctrl+K opens search from any page (UI-2.8).
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        // Never over the drawer: replacing it would drop what was typed there.
        setOpened((prev) =>
          prev.overlay === "shelf" ? prev : { overlay: "search", on: entry.current },
        );
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [setOverlay]);

  return (
    <div className="min-h-dvh lg:flex">
      <a
        href="#main"
        className={`sr-only rounded-md bg-white px-3 py-2 text-sm focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 dark:bg-neutral-900 ${focusRing}`}
      >
        Skip to content
      </a>

      {/* Phone and tablet header (10, Phone: home) */}
      <header
        className={`sticky top-0 z-30 ${task ? "hidden" : "flex"} items-center justify-between border-b border-neutral-200 bg-neutral-50/95 px-4 pt-[env(safe-area-inset-top)] backdrop-blur lg:hidden dark:border-neutral-800 dark:bg-neutral-950/95`}
      >
        <Link
          to="/"
          className={`font-display flex min-h-11 items-center rounded-md text-lg font-semibold ${focusRing}`}
        >
          Kitchen ERP
        </Link>
        <span
          role="img"
          aria-label={`Signed in as ${user.display_name}`}
          title={user.display_name}
          className="flex size-9 items-center justify-center rounded-full bg-neutral-200 text-sm font-semibold text-neutral-800 dark:bg-neutral-800 dark:text-neutral-200"
        >
          {initials(user.display_name)}
        </span>
      </header>

      {/* Desktop sidebar */}
      <aside className="hidden w-60 shrink-0 border-r border-neutral-200 bg-neutral-100 p-3 lg:sticky lg:top-0 lg:flex lg:h-dvh lg:flex-col dark:border-neutral-800 dark:bg-neutral-900/60">
        <Link
          to="/"
          className={`font-display mb-3 rounded-md px-3 py-2 text-xl font-semibold ${focusRing}`}
        >
          Kitchen ERP
        </Link>
        <div className="mb-4 flex gap-2 px-1">
          <button
            type="button"
            onClick={() => setOverlay("search")}
            className={`${chromeButton} flex-1 justify-between border border-neutral-300 bg-white dark:border-neutral-700 dark:bg-neutral-900 ${focusRing}`}
          >
            <span>Search</span>
            <kbd className="text-xs text-neutral-600 dark:text-neutral-400">{shortcut}</kbd>
          </button>
          <button
            type="button"
            onClick={() => setOverlay("capture")}
            className={`${captureButton} ${focusRing}`}
          >
            Capture
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">
          <Nav id="desktop-nav" />
        </div>
      </aside>

      {/* Below lg the tab bar covers the bottom 84px, so the page ends above it.
          A task screen has no header, so it clears the top safe area itself. */}
      <main
        id="main"
        tabIndex={-1}
        data-wide={wide || undefined}
        className={`mx-auto w-full ${wide ? "max-w-7xl" : "max-w-4xl"} flex-1 px-4 md:px-8 lg:py-8 ${
          task
            ? "pt-[calc(1.5rem+env(safe-area-inset-top))] pb-6"
            : "pt-6 pb-[calc(6.5rem+env(safe-area-inset-bottom))]"
        }`}
      >
        <NewVersionNotice />
        <ChromeContext.Provider value={chrome}>
          <NoticeProvider>
            <PageErrorBoundary key={location.pathname}>
              <Outlet />
            </PageErrorBoundary>
            {/* Inside the provider, so its Save can show the notice on this page. */}
            {overlay === "shelf" ? (
              <ShelfPriceDrawer arrival={shelfArrival} onClose={close} />
            ) : null}
          </NoticeProvider>
        </ChromeContext.Provider>
      </main>

      {task ? null : (
        <TabBar
          onCapture={() => setOverlay("capture")}
          onSearch={() => setOverlay("search")}
          onMore={() => setOverlay(overlay === "more" ? null : "more")}
          moreOpen={overlay === "more"}
        />
      )}

      {overlay === "search" ? <SearchPalette onClose={close} /> : null}
      {overlay === "capture" ? (
        <CaptureSheet
          onClose={close}
          onShelfPrice={(state) => {
            setShelfArrival(state);
            setOverlay("shelf");
          }}
        />
      ) : null}
      {overlay === "more" ? <MoreSheet onClose={close} /> : null}
    </div>
  );
}
