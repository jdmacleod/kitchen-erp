import { useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { useParams } from "react-router";
import { productTitle, useUnits } from "../../api/catalog";
import { purchaseKeys, type PurchaseLine } from "../../api/purchases";
import { QuickPackEditor } from "../pricebook/QuickPackEditor";
import { Button } from "../ui";
import { BestBy } from "./BestBy";
import { RememberCode } from "./RememberCode";

/** What a line under review offers beside its product: its code, best-by date and pack. */
export function LineExtras({ line }: { line: PurchaseLine }) {
  const { id = "" } = useParams<{ id: string }>();
  return (
    <>
      <RememberCode line={line} />
      {line.product && line.line_kind === "item" ? (
        <>
          <div className="mt-1 text-sm">
            <BestBy purchaseId={id} line={line} inReview />
          </div>
          <AddPack purchaseId={id} line={line} />
        </>
      ) : null}
    </>
  );
}

/**
 * "Add the pack size", while the package may still be at hand (issue 592): only where the
 * price is for a counted thing and its ingredient is priced by weight or volume, so the
 * price can't compare without one. Never asked for: the receipt commits either way.
 */
function AddPack({ purchaseId, line }: { purchaseId: string; line: PurchaseLine }) {
  const client = useQueryClient();
  const units = useUnits().data;
  const [open, setOpen] = useState(false);
  const [saved, setSaved] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const product = line.product;
  if (saved)
    return (
      <p role="status" className="mt-1 text-sm text-neutral-600 dark:text-neutral-400">
        Pack saved.
      </p>
    );
  const counted = units?.find((u) => u.code === (line.unit ?? "each"))?.dimension === "count";
  if (!product?.canonical_unit || product.pack_qty !== null) return null;
  if (!counted || product.canonical_unit === "each") return null;
  if (!open)
    return (
      <Button
        ref={button}
        variant="ghost"
        className="mt-1 self-start px-2 text-xs"
        onClick={() => setOpen(true)}
      >
        Add the pack size
      </Button>
    );
  return (
    // The review's one-key shortcuts must not hear what is typed here.
    // eslint-disable-next-line jsx-a11y/no-static-element-interactions
    <div onKeyDown={(e) => e.stopPropagation()}>
      <QuickPackEditor
        productId={product.id}
        title={productTitle(product)}
        canonicalUnit={product.canonical_unit}
        onSaved={() => {
          setSaved(true);
          void client.invalidateQueries({ queryKey: purchaseKeys.purchase(purchaseId) });
        }}
        onCancel={() => {
          setOpen(false);
          // Once the button is back in the document.
          requestAnimationFrame(() => button.current?.focus());
        }}
      />
    </div>
  );
}
