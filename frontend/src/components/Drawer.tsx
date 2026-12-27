import { useId, useRef, useState, type ReactNode, type RefObject } from "react";
import { useModal, type FocusOnClose } from "./Dialog";
import { Button, sectionHeading } from "./ui";

interface DrawerProps {
  title: string;
  /** What the drawer creates, for the unsaved-input bar: "Discard this product?". */
  thing: string;
  /** The form holds typed input, so closing must ask first (D5). */
  dirty: boolean;
  onClose: () => void;
  /** The id of the form inside, which the footer's primary button submits. */
  formId: string;
  primaryLabel: string;
  busy?: boolean;
  busyLabel?: string;
  /** The primary action cannot run yet, e.g. an import with nothing to change. */
  primaryDisabled?: boolean;
  /** Another action beside the primary, e.g. "Save and scan another". */
  secondaryAction?: ReactNode;
  /**
   * False when there is no form to act on (e.g. an empty state in its place):
   * the footer offers only Close, never buttons that cannot work.
   */
  actions?: boolean;
  /**
   * Where focus goes when the drawer closes. A page that focuses the row it has
   * just created sets this to `"caller"` before closing, so this drawer's
   * cleanup does not take focus straight back off it (`useModal`).
   */
  returnFocus?: RefObject<FocusOnClose>;
  children: ReactNode;
}

/**
 * A right-side drawer for creating things (spec 08: Drawer). Mounted only while
 * open. 460px on desktop, the full width on a phone, with Cancel and the primary
 * action in a sticky footer.
 *
 * With typed input, Escape, a backdrop click and Cancel do not close it: they show
 * an inline squash bar asking to discard, and focus goes to Keep editing (D5).
 */
export function Drawer({
  title,
  thing,
  dirty,
  onClose,
  formId,
  primaryLabel,
  busy = false,
  busyLabel,
  primaryDisabled = false,
  secondaryAction,
  actions = true,
  returnFocus,
  children,
}: DrawerProps) {
  const titleId = useId();
  const panel = useRef<HTMLDivElement>(null);
  const keepEditing = useRef<HTMLButtonElement>(null);
  const [asking, setAsking] = useState(false);

  const requestClose = () => {
    if (!dirty) {
      onClose();
      return;
    }
    setAsking(true);
    // After the bar renders.
    queueMicrotask(() => keepEditing.current?.focus());
  };
  useModal(panel, true, requestClose, undefined, returnFocus);

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div
        aria-hidden="true"
        data-testid="drawer-backdrop"
        className="overlay-scrim absolute inset-0 bg-neutral-950/40"
        onClick={requestClose}
      />
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className="overlay-drawer relative flex h-full w-full flex-col bg-white shadow-xl outline-none sm:m-2 sm:h-[calc(100%-1rem)] sm:w-[460px] sm:rounded-xl dark:bg-neutral-900"
      >
        <header className="border-b border-neutral-200 px-5 py-4 dark:border-neutral-800">
          <h2 id={titleId} className={sectionHeading}>
            {title}
          </h2>
        </header>
        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">{children}</div>
        <footer className="border-t border-neutral-200 px-5 py-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] dark:border-neutral-800">
          {asking ? (
            <div
              role="alert"
              className="mb-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-100"
            >
              <p>Discard this {thing}? What you typed will be lost.</p>
              <div className="mt-2 flex flex-wrap gap-2">
                <Button ref={keepEditing} variant="secondary" onClick={() => setAsking(false)}>
                  Keep editing
                </Button>
                <Button variant="danger" onClick={onClose}>
                  Discard
                </Button>
              </div>
            </div>
          ) : null}
          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="secondary" onClick={requestClose}>
              {actions ? "Cancel" : "Close"}
            </Button>
            {actions ? (
              <>
                {secondaryAction}
                <Button type="submit" form={formId} disabled={busy || primaryDisabled}>
                  {busy ? (busyLabel ?? primaryLabel) : primaryLabel}
                </Button>
              </>
            ) : null}
          </div>
        </footer>
      </div>
    </div>
  );
}
