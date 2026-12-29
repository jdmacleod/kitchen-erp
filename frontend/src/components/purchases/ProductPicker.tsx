import { useState, type KeyboardEvent, type RefObject } from "react";
import {
  catalogErrorMessage,
  formatPack,
  isPositiveDecimal,
  productTitle,
  useCreateProduct,
  type CanonicalUnit,
  type Product,
  type ProductCreateInput,
  type SearchHit,
} from "../../api/catalog";
import { api } from "../../api/client";
import { asksSymbology, type BarcodeSymbology } from "../../lib/barcode";
import { AlreadyInCatalog, sameFromError } from "../catalog/AlreadyInCatalog";
import { BarcodeSymbologyPrompt, SYMBOLOGY_REQUIRED } from "../catalog/BarcodeSymbologyPrompt";
import { Badge, labelClass } from "../catalog/fields";
import {
  choiceInput,
  IngredientPicker,
  needsCategory,
  type IngredientChoice,
} from "../catalog/IngredientPicker";
import { ProductTypeahead } from "../catalog/ProductTypeahead";
import { UnitSelect } from "../catalog/UnitSelect";
import { Alert, Button, Field } from "../ui";

/** What an entry line needs to know about its product. */
export interface ProductRef {
  id: string;
  name: string;
  brand: string | null;
  pack_qty: string | null;
  pack_unit: string | null;
  pack_count?: number | null;
  piece_name?: string | null;
  ingredient?: { id: string; name: string; canonical_unit: CanonicalUnit };
}

export function productRefFromHit(hit: SearchHit): ProductRef {
  return {
    id: hit.id,
    name: hit.name,
    brand: hit.brand,
    pack_qty: hit.pack_qty,
    pack_unit: hit.pack_unit,
    pack_count: hit.pack_count,
    piece_name: hit.piece_name,
    ingredient: {
      id: hit.ingredient.id,
      name: hit.ingredient.name,
      canonical_unit: hit.ingredient.canonical_unit,
    },
  };
}

export function productRefFromProduct(p: Product): ProductRef {
  return {
    id: p.id,
    name: p.name,
    brand: p.brand,
    pack_qty: p.pack_qty,
    pack_unit: p.pack_unit,
    pack_count: p.pack_count,
    piece_name: p.piece_name,
    ingredient: {
      id: p.ingredient.id,
      name: p.ingredient.name,
      canonical_unit: p.ingredient.canonical_unit,
    },
  };
}

interface ProductPickerProps {
  id: string;
  label?: string;
  hideLabel?: boolean;
  value: ProductRef | null;
  onChange: (product: ProductRef | null) => void;
  /** Called after a product is chosen or created, e.g. to move focus on. */
  onPicked?: (product: ProductRef) => void;
  disabled?: boolean;
  autoFocus?: boolean;
  inputRef?: RefObject<HTMLInputElement | null>;
  hint?: string;
  /** The receipt line being identified: it names a new product and suggests its ingredient (#88). */
  lineText?: string | null;
  /** The barcode that line prints: a new product starts with it, to clear or keep (issue 456). */
  lineBarcode?: string | null;
}

/** A receipt line's wording as a product name to start from: "WT BROCCOLI CROWNS" → "Wt broccoli crowns". */
export function nameFromLine(text: string | null | undefined): string {
  const lower = (text ?? "").trim().toLowerCase();
  return lower ? lower[0].toUpperCase() + lower.slice(1) : "";
}

/**
 * Choose a product by typeahead, or create one (and its ingredient) inline.
 * Once chosen the product is shown as text with a Change button. The creation
 * form is not a <form>, so it can sit inside the purchase form without nesting.
 */
export function ProductPicker({
  id,
  label = "Product",
  hideLabel = false,
  value,
  onChange,
  onPicked,
  disabled,
  autoFocus,
  inputRef,
  hint,
  lineText,
  lineBarcode,
}: ProductPickerProps) {
  const [creating, setCreating] = useState(false);
  // What was searched for is what the new product is most likely called.
  const [typed, setTyped] = useState("");

  const pick = (product: ProductRef) => {
    setCreating(false);
    onChange(product);
    onPicked?.(product);
  };

  if (value) {
    return (
      <div className="flex flex-col gap-1">
        <span className={hideLabel ? "sr-only" : labelClass} id={`${id}-label`}>
          {label}
        </span>
        <div
          className="flex min-h-11 lg:min-h-10 flex-wrap items-center justify-between gap-2 rounded-md border border-neutral-300 bg-neutral-50 px-3 py-1 text-sm dark:border-neutral-700 dark:bg-neutral-900"
          role="group"
          aria-labelledby={`${id}-label`}
        >
          <span data-testid={`${id}-choice`} className="min-w-0">
            <span className="font-medium">{productTitle(value)}</span>
            {formatPack(value.pack_qty, value.pack_unit) ? (
              <span className="text-neutral-600 dark:text-neutral-400">
                {" "}
                · {formatPack(value.pack_qty, value.pack_unit)}
              </span>
            ) : null}
          </span>
          <Button
            variant="ghost"
            className="min-h-11 lg:min-h-8 px-2"
            disabled={disabled}
            onClick={() => onChange(null)}
          >
            Change
          </Button>
        </div>
      </div>
    );
  }

  if (creating) {
    return (
      <InlineProductCreate
        id={`${id}-new`}
        onCreated={pick}
        onCancel={() => setCreating(false)}
        disabled={disabled}
        initialName={typed.trim() || nameFromLine(lineText)}
        suggestFrom={lineText ?? undefined}
        initialBarcode={lineBarcode ?? undefined}
        barcodeHint={
          lineBarcode ? "Read from the receipt line. Clear it to leave it out." : undefined
        }
      />
    );
  }

  return (
    <div className="flex flex-col gap-1">
      {/* "New product" wraps under the box once the box would be under 10rem, and
          the box itself can shrink to whatever its column has: a hard minimum
          pushed the picker into the Quantity field on the purchase form. */}
      <div className="flex flex-wrap items-end gap-2">
        <div className="min-w-0 flex-1 basis-40">
          <ProductTypeahead
            id={id}
            label={label}
            hideLabel={hideLabel}
            placeholder="Type to search products"
            hint={hint}
            onSelect={(hit) => pick(productRefFromHit(hit))}
            onTextChange={setTyped}
            onCreate={(name) => {
              setTyped(name);
              setCreating(true);
            }}
            autoFocus={autoFocus}
            inputRef={inputRef}
            disabled={disabled}
          />
        </div>
        <Button
          variant="secondary"
          disabled={disabled}
          onClick={() => setCreating(true)}
          className="whitespace-nowrap"
        >
          New product
        </Button>
      </div>
    </div>
  );
}

interface InlineProductCreateProps {
  id: string;
  onCreated: (product: ProductRef) => void;
  onCancel: () => void;
  disabled?: boolean;
  /** A scanned or typed barcode no product has yet (UI-4.7); shows the barcode field. */
  initialBarcode?: string;
  /** Where that barcode came from, under its field. */
  barcodeHint?: string;
  /** What was typed in the search that found nothing. */
  initialName?: string;
  /** A receipt line whose named ingredients the ingredient box offers. */
  suggestFrom?: string;
}

/**
 * The few product fields that matter at the shelf or the market: ingredient
 * (existing or new by name), brand, name, and pack. Enter creates; Escape
 * cancels. Everything else about the product can be edited later.
 */
export function InlineProductCreate({
  id,
  onCreated,
  onCancel,
  disabled,
  initialBarcode,
  barcodeHint,
  initialName = "",
  suggestFrom,
}: InlineProductCreateProps) {
  const create = useCreateProduct();
  const [ingredient, setIngredient] = useState<IngredientChoice | null>(null);
  const [brand, setBrand] = useState("");
  const [name, setName] = useState(initialName);
  const [barcode, setBarcode] = useState(initialBarcode ?? "");
  const [symbology, setSymbology] = useState<BarcodeSymbology | null>(null);
  const [packQty, setPackQty] = useState("");
  const [packUnit, setPackUnit] = useState("");
  const [invalid, setInvalid] = useState<string | null>(null);
  // What was last sent, to send again with "Create anyway" (issue 348).
  const [lastInput, setLastInput] = useState<ProductCreateInput | null>(null);
  const same = sameFromError(create.error);
  const busy = disabled || create.isPending;
  const pickExisting = async (id: string) =>
    onCreated(productRefFromProduct(await api<Product>(`/products/${id}`)));

  const submit = () => {
    if (!ingredient) {
      setInvalid("Choose an ingredient, or create a new one by name.");
      return;
    }
    if (needsCategory(ingredient)) {
      setInvalid("Choose a category for the new ingredient.");
      return;
    }
    if (!name.trim()) {
      setInvalid("A product name is required.");
      return;
    }
    const hasQty = packQty.trim() !== "";
    if (hasQty !== (packUnit !== "")) {
      setInvalid("Give both a pack quantity and a pack unit, or neither.");
      return;
    }
    if (hasQty && !isPositiveDecimal(packQty)) {
      setInvalid("Pack quantity must be a positive number.");
      return;
    }
    if (asksSymbology(barcode) && !symbology) {
      setInvalid(SYMBOLOGY_REQUIRED);
      return;
    }
    setInvalid(null);

    const input: ProductCreateInput = { name: name.trim(), ...choiceInput(ingredient) };
    if (brand.trim()) input.brand = brand.trim();
    if (barcode.trim()) input.barcode = barcode.trim();
    if (symbology && asksSymbology(barcode)) input.barcode_symbology = symbology;
    if (hasQty) {
      input.pack_qty = packQty.trim();
      input.pack_unit = packUnit;
    }
    send(input);
  };

  const send = (input: ProductCreateInput & { allow_duplicate?: boolean }) => {
    setLastInput(input);
    create.mutate(input, { onSuccess: (product) => onCreated(productRefFromProduct(product)) });
  };

  // Keys never reach the surrounding form: Enter here creates the product
  // rather than committing a line or saving the purchase.
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      onCancel();
      return;
    }
    if (event.key !== "Enter") return;
    event.stopPropagation();
    if (event.isDefaultPrevented()) return; // the ingredient box chose an option
    const target = event.target as HTMLElement;
    if (target.tagName === "BUTTON" || target.getAttribute("role") === "combobox") return;
    event.preventDefault();
    if (!busy) submit();
  };

  return (
    <div
      role="group"
      aria-label="New product"
      onKeyDown={onKeyDown}
      className="flex flex-col gap-3 rounded-md border border-neutral-300 bg-neutral-100 p-3 dark:border-neutral-700 dark:bg-neutral-900"
    >
      <p className="text-sm font-medium">
        New product <Badge>created with this entry</Badge>
      </p>
      {invalid ? <Alert tone="error">{invalid}</Alert> : null}
      {same && lastInput ? (
        <AlreadyInCatalog
          products={same}
          busy={busy}
          onUse={(p) => void pickExisting(p.id)}
          onCreateAnyway={() => send({ ...lastInput, allow_duplicate: true })}
        />
      ) : create.error ? (
        <Alert tone="error">{catalogErrorMessage(create.error)}</Alert>
      ) : null}
      <IngredientPicker
        id={`${id}-ingredient`}
        value={ingredient}
        onChange={setIngredient}
        disabled={busy}
        suggestFrom={suggestFrom}
      />
      <div className="grid gap-3 sm:grid-cols-2">
        <Field
          id={`${id}-brand`}
          label="Brand"
          autoComplete="off"
          value={brand}
          onChange={(e) => setBrand(e.target.value)}
          disabled={busy}
        />
        <Field
          id={`${id}-name`}
          label="Name"
          autoComplete="off"
          required
          value={name}
          onChange={(e) => setName(e.target.value)}
          disabled={busy}
        />
      </div>
      {initialBarcode !== undefined ? (
        <Field
          id={`${id}-barcode`}
          label="Barcode"
          hint={barcodeHint}
          inputMode="numeric"
          autoComplete="off"
          value={barcode}
          onChange={(e) => {
            setBarcode(e.target.value);
            setSymbology(null);
          }}
          disabled={busy}
        />
      ) : null}
      <BarcodeSymbologyPrompt
        name={`${id}-barcode-symbology`}
        barcode={barcode}
        value={symbology}
        onChange={setSymbology}
        disabled={busy}
      />
      <div className="grid gap-3 sm:grid-cols-2">
        <Field
          id={`${id}-pack-qty`}
          label="Pack quantity"
          inputMode="decimal"
          autoComplete="off"
          value={packQty}
          onChange={(e) => setPackQty(e.target.value)}
          disabled={busy}
          hint="Both pack fields or neither."
        />
        <UnitSelect
          id={`${id}-pack-unit`}
          label="Pack unit"
          value={packUnit}
          onChange={setPackUnit}
          emptyLabel="No pack"
          disabled={busy}
        />
      </div>
      <div className="flex flex-wrap gap-2">
        <Button onClick={submit} disabled={busy}>
          {create.isPending ? "Creating…" : "Create product"}
        </Button>
        <Button variant="secondary" onClick={onCancel} disabled={busy}>
          Cancel
        </Button>
      </div>
    </div>
  );
}
