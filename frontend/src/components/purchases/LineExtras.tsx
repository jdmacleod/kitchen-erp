import { useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { useParams } from "react-router";
import { productTitle, useUnits } from "../../api/catalog";
import { purchaseKeys, type PurchaseLine } from "../../api/purchases";
import { QuickPackEditor } from "../pricebook/QuickPackEditor";
import { Button } from "../ui";
import { BestBy } from "./BestBy";
import { RememberCode } from "./RememberCode";

interface LineExtrasProps {
  line: PurchaseLine;
  /** The line being worked on: only it offers a pack, on cards as in the table. */
  current: boolean;
  /** Its pack editor is open. The review holds this, so it can hold the layout too. */
  packing: boolean;
  onPacking: (open: boolean) => void;
}

/** What a line under review offers beside its product: its code, best-by date and pack. */
export function LineExtras({ line, current, packing, onPacking }: LineExtrasProps) {
  const { id = "" } = useParams<{ id: string }>();
  return (
    <>
      <RememberCode line={line} />
      {line.product && line.line_kind === "item" ? (
        <>
          <div className="mt-1 text-sm">
            <BestBy purchaseId={id} line={line} inReview />
          </div>
          {current || packing ? (
            <AddPack
              key={line.product.id}
              purchaseId={id}
              line={line}
              open={packing}
              onOpen={onPacking}
            />
          ) : null}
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
function AddPack({
  purchaseId,
  line,
  open,
  onOpen,
}: {
  purchaseId: string;
  line: PurchaseLine;
  open: boolean;
  onOpen: (open: boolean) => void;
}) {
  const client = useQueryClient();
  const units = useUnits().data;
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
        onClick={() => onOpen(true)}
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
          onOpen(false);
          void client.invalidateQueries({ queryKey: purchaseKeys.purchase(purchaseId) });
        }}
        onCancel={() => {
          onOpen(false);
          // Once the button is back in the document.
          requestAnimationFrame(() => button.current?.focus());
        }}
      />
    </div>
  );
}
