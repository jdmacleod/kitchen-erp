import { useState } from "react";
import {
  useBrandCheck,
  type BrandCheckInput,
  type BrandDropped,
  type PriceBasis,
  type ProductKind,
} from "../../api/proposals";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { Button } from "../ui";
import type { IngredientChoice } from "./IngredientPicker";

/** What accepting would do with a produce brand (03, 1H; issue 694), and the person's say. */
export interface BrandOutcome {
  brand: string;
  /** Why it would be dropped; null when it is kept by itself. */
  dropped: BrandDropped | null;
  keeping: boolean;
  setKeeping: (keep: boolean) => void;
  /** The kind it starts with instead, while the brand is being dropped. */
  kind: ProductKind | undefined;
  /** The answer for what is on the page now hasn't come; accepting waits for it. */
  checking: boolean;
}

/** The ingredient chosen, by id or as it will be made. */
function about(ingredient: IngredientChoice) {
  if (ingredient.kind === "existing") return { ingredient_id: ingredient.ingredient.id };
  return { ingredient_name: ingredient.name, ingredient_category: ingredient.category };
}

/** The edits the rule reads; a half-typed barcode would only be refused. */
export function brandEdits(edits: Record<string, unknown>): Record<string, unknown> {
  return Object.fromEntries(
    Object.entries(edits).filter(([name]) => name === "brand" || name === "pack"),
  );
}

/** Asks the server's rule, once there is an ingredient and a brand to ask about. */
export function useBrandOutcome({
  proposalId,
  ingredient,
  brand: chosen,
  edits,
  price,
}: {
  proposalId: string;
  ingredient: IngredientChoice | null;
  brand: unknown;
  edits: Record<string, unknown>;
  price: PriceBasis | null;
}): BrandOutcome {
  const brand = typeof chosen === "string" ? chosen.trim() : "";
  // Keeping is for the brand it was said of: another one asks again.
  const [kept, setKept] = useState<string | null>(null);
  const asked = ingredient && brand ? { ...about(ingredient), edits, price } : null;
  // Typing asks once it pauses; as text, so that the same question is asked once.
  const now = JSON.stringify(asked);
  const question = useDebouncedValue(now);
  const check = useBrandCheck(proposalId, JSON.parse(question) as BrandCheckInput | null);
  const dropped = (asked && check.data?.dropped) ?? null;
  const keeping = kept === brand;
  return {
    brand,
    dropped,
    keeping,
    setKeeping: (keep) => setKept(keep ? brand : null),
    kind: dropped && !keeping ? check.data?.kind : undefined,
    // A check that failed doesn't hold accepting up: the server applies its rule anyway.
    checking: asked !== null && (now !== question || check.isPending || check.isPlaceholderData),
  };
}

function why(brand: string, dropped: BrandDropped): string {
  if (dropped === "store_name")
    return `“${brand}” is a store's name, so this will be saved without a brand.`;
  if (dropped === "not_a_brand")
    return `“${brand}” doesn't look like a brand, so this will be saved without one.`;
  return "Loose produce is saved without a brand, so this one will be left out.";
}

/** Says a brand will be dropped before it happens, and lets the person keep it. */
export function BrandNote({ outcome }: { outcome: BrandOutcome }) {
  const { brand, dropped, keeping, setKeeping } = outcome;
  if (!dropped) return null;
  return (
    <div role="status" className="mt-1 flex flex-wrap items-center gap-2 text-sm">
      <span>{keeping ? `“${brand}” will be saved as the brand.` : why(brand, dropped)}</span>
      <Button variant="secondary" onClick={() => setKeeping(!keeping)}>
        {keeping ? "Leave it out" : "Keep the brand"}
      </Button>
    </div>
  );
}
