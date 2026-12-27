import { useEffect, useRef, type ReactNode, type RefObject } from "react";

/** Where focus goes when a modal closes; see `returnFocus`. */
export type FocusOnClose = boolean | "caller";

export const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

interface DialogProps {
  open: boolean;
  onClose: () => void;
  /** The id of the element that names the dialog. */
  labelledBy: string;
  /**
   * "center" is a dialog in the middle of the screen. "sheet" rises from the bottom
   * below lg (1024px, G19) and becomes a small centred dialog at lg and wider (G14).
   * "screen" fills the screen below lg (the Search tab, docs/spec/09) and is a
   * dialog in the middle of the screen at lg and wider.
   */
  placement?: "center" | "sheet" | "screen";
  /** Where focus goes on open; the first focusable element otherwise. */
  initialFocus?: RefObject<HTMLElement | null>;
  /**
   * Where focus goes when this closes, read at close time because a page sets it
   * while the modal is open:
   *
   * - `true` (default): back to whatever opened it, which is what a dismissal wants;
   * - `false`: this close navigated, so focus the new page's content (`#main`);
   * - `"caller"`: the caller focuses something itself and the modal must not
   *   touch focus. The modal's cleanup is a passive effect, so it runs *after*
   *   refs attach — without this it would take focus back off an element the
   *   caller had just focused. A caller using this must always focus something.
   */
  returnFocus?: RefObject<FocusOnClose>;
  className?: string;
  children: ReactNode;
}

/**
 * The keyboard contract every modal shares (spec 08: Dialog, Drawer): focus moves
 * in on open, Tab stays inside, Escape asks to close, and focus returns to whatever
 * opened it.
 */
export function useModal(
  panel: RefObject<HTMLElement | null>,
  open: boolean,
  onEscape: () => void,
  initialFocus?: RefObject<HTMLElement | null>,
  returnFocus?: RefObject<FocusOnClose>,
) {
  const onEscapeRef = useRef(onEscape);
  useEffect(() => {
    onEscapeRef.current = onEscape;
  });

  useEffect(() => {
    if (!open) return;
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const first =
      initialFocus?.current ??
      panel.current?.querySelector<HTMLElement>(FOCUSABLE) ??
      panel.current;
    first?.focus();

    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onEscapeRef.current();
        return;
      }
      if (event.key !== "Tab" || !panel.current) return;
      const items = [...panel.current.querySelectorAll<HTMLElement>(FOCUSABLE)];
      if (items.length === 0) return;
      const [head, tail] = [items[0], items[items.length - 1]];
      if (event.shiftKey && document.activeElement === head) {
        event.preventDefault();
        tail.focus();
      } else if (!event.shiftKey && document.activeElement === tail) {
        event.preventDefault();
        head.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    // returnFocus is a flag the page sets while the dialog is open ("this close
    // navigated"), not a DOM node, so the cleanup must read its value at close.
    const navigatedFlag = returnFocus;
    return () => {
      document.removeEventListener("keydown", onKey);
      // A dismissal returns focus to the opener. A close that navigated (a
      // search result, a Capture mode) sends it to the new page's content, so
      // keyboard and screen-reader users start where they arrived. "caller"
      // leaves focus alone: the page is focusing a row it has just created, and
      // this cleanup runs after that row's ref, so touching focus here would
      // undo it.
      if (navigatedFlag?.current === "caller") return;
      if (navigatedFlag && !navigatedFlag.current) document.getElementById("main")?.focus();
      else if (opener?.isConnected) opener.focus();
    };
  }, [open, initialFocus, panel, returnFocus]);
}

/**
 * A modal over a scrim. Focus moves in on open, Tab stays inside, Escape or a click
 * on the scrim closes it, and focus returns to whatever opened it.
 */
export function Dialog({
  open,
  onClose,
  labelledBy,
  placement = "center",
  initialFocus,
  returnFocus,
  className = "",
  children,
}: DialogProps) {
  const panel = useRef<HTMLDivElement>(null);
  useModal(panel, open, onClose, initialFocus, returnFocus);

  if (!open) return null;

  const position = {
    sheet: "items-end lg:items-center lg:justify-center",
    screen: "lg:items-start lg:justify-center lg:px-4 lg:pt-[12vh]",
    center: "items-start justify-center pt-[12vh] px-4",
  }[placement];
  const shape = {
    sheet: "w-full rounded-t-xl lg:w-[28rem] lg:rounded-xl",
    screen:
      "flex h-dvh w-full flex-col pt-[env(safe-area-inset-top)] lg:block lg:h-auto lg:max-w-[40rem] lg:rounded-xl lg:pt-0",
    center: "w-full max-w-[40rem] rounded-xl",
  }[placement];

  return (
    <div className={`fixed inset-0 z-50 flex ${position}`}>
      <div
        aria-hidden="true"
        className="overlay-scrim absolute inset-0 bg-neutral-950/40"
        onClick={onClose}
      />
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-labelledby={labelledBy}
        tabIndex={-1}
        className={`overlay-dialog relative bg-white shadow-xl outline-none dark:bg-neutral-900 ${shape} ${className}`}
      >
        {children}
      </div>
    </div>
  );
}
