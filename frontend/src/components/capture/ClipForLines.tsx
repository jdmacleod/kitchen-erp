import { api } from "../../api/client";
import { purchaseErrorMessage } from "../../api/purchases";
import { useApplyToIdentify } from "../../api/toIdentify";
import { announceClip, clearClipTarget, type ClipTarget } from "../../lib/clipFor";
import { Alert, Button, focusRing } from "../ui";

/** Whether the clip is for the marked lines: as chosen, else when it is their store's page,
 * or a maker's, clipped because the store had none (issue 683). */
export function usesTarget(
  target: ClipTarget | null,
  chosen: boolean | null,
  storeId: string | null,
  isMakers = false,
): boolean {
  if (target === null) return false;
  return chosen ?? (isMakers || storeId === target.vendor_id);
}

/** The capture's `for_lines`, when the clip is for the marked lines. */
export function linesFor(
  target: ClipTarget | null,
  use: boolean,
): { vendor_id: string; raw_text_norm: string } | undefined {
  return use && target
    ? { vendor_id: target.vendor_id, raw_text_norm: target.raw_text_norm }
    : undefined;
}

/** After a save: the marked lines are spoken for, and other tabs hear of the clip. */
export function clipSaved(usedTarget: boolean): void {
  if (usedTarget) clearClipTarget();
  announceClip();
}

/** What the page is called, when it has no word in common with the marked lines. */
export interface Mismatch {
  title: string;
}

/** How long a save waits to hear whether the page is about the lines. */
const CHECK_MS = 3000;

/** Asks whether the page and the marked lines share a word (issue 684). Not knowing, or
 * not knowing soon, is no reason to warn or to hold up a save. */
export function checkLines(...args: Parameters<typeof askLines>): Promise<Mismatch | null> {
  const late = new Promise<null>((resolve) => setTimeout(() => resolve(null), CHECK_MS));
  return Promise.race([askLines(...args), late]);
}

async function askLines(
  target: ClipTarget | null,
  page: {
    page_url: string;
    title: string;
    meta: Record<string, string>;
    structured_data: string[];
  },
): Promise<Mismatch | null> {
  if (!target) return null;
  try {
    const found = await api<{ title: string | null; shares_word: boolean }>(
      "/product-captures/line-check",
      {
        method: "POST",
        body: {
          page_url: page.page_url,
          title: page.title,
          meta: page.meta,
          structured_data: page.structured_data,
          for_lines: linesFor(target, true),
        },
      },
    );
    return found.shares_word ? null : { title: found.title ?? page.title };
  } catch {
    return null;
  }
}

/** The page is about something else than the marked lines: says both, and the person picks. */
export function MismatchChoice({
  target,
  mismatch,
  disabled,
  onSave,
}: {
  target: ClipTarget;
  mismatch: Mismatch;
  disabled: boolean;
  onSave: (forLines: boolean) => void;
}) {
  return (
    <div
      role="group"
      aria-label="This page may be about something else"
      className="flex flex-col gap-3 rounded-md border border-amber-400 p-3 text-sm dark:border-amber-600"
    >
      <p className="text-amber-900 dark:text-amber-200">
        This page says {mismatch.title ? mismatch.title : "something else"}. The line says{" "}
        <span className="font-mono">{target.raw_text_norm}</span>.
      </p>
      <Button variant="secondary" disabled={disabled} onClick={() => onSave(true)}>
        Save for this line anyway
      </Button>
      <Button variant="secondary" disabled={disabled} onClick={() => onSave(false)}>
        Save without the line
      </Button>
    </div>
  );
}

function lines(n: number): string {
  return `${n} ${n === 1 ? "line" : "lines"}`;
}

/**
 * "Use for <wording> at <store>": the To identify group a card marked before this
 * page was clipped (04, 2D). Accepting the saved page identifies those lines.
 */
export function ClipForLinesChoice({
  target,
  checked,
  onChange,
}: {
  target: ClipTarget;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <label className="inline-flex min-h-11 items-center gap-2 text-sm">
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className={`size-4 ${focusRing}`}
      />
      <span>
        Use for <span className="font-mono">{target.raw_text_norm}</span> at {target.vendor_name} (
        {lines(target.line_count)})
      </span>
    </label>
  );
}

/** The page is a product already: identify the marked lines as it, without saving. */
export function UseKnownForLines({
  target,
  product,
}: {
  target: ClipTarget;
  product: { product_id: string; name: string };
}) {
  const apply = useApplyToIdentify();
  if (apply.isSuccess)
    return (
      <Alert tone="success">
        Matched {lines(apply.data.applied)} reading {target.raw_text_norm} to {product.name}.
      </Alert>
    );
  return (
    <div className="flex flex-col gap-2">
      <Button
        variant="secondary"
        disabled={apply.isPending}
        onClick={() =>
          apply.mutate(
            {
              vendor_id: target.vendor_id,
              raw_text_norm: target.raw_text_norm,
              product_id: product.product_id,
            },
            {
              onSuccess: () => {
                clearClipTarget();
                announceClip();
              },
            },
          )
        }
      >
        Use {product.name} for {target.raw_text_norm}
      </Button>
      {apply.error ? <Alert tone="error">{purchaseErrorMessage(apply.error)}</Alert> : null}
    </div>
  );
}
