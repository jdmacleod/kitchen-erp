import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import {
  formatPack,
  ingredientSummary,
  productTitle,
  useCreateProduct,
  useIngredient,
  useProducts,
  useUnits,
  type IngredientSummary,
  type Product,
  type ProductCreateInput,
  type ProductListItem,
} from "../../api/catalog";
import { api, errorMessage } from "../../api/client";
import { useProductsHelper, type KnownProduct } from "../../api/proposals";
import { otherError, RefusedCreate } from "../../components/catalog/AlreadyInCatalog";
import { DuplicatePairs } from "../../components/catalog/DuplicatePairs";
import { Badge, QualityStars } from "../../components/catalog/fields";
import { choiceInput, type IngredientChoice } from "../../components/catalog/IngredientPicker";
import { ProductThumb } from "../../components/catalog/ProductThumb";
import { StoreBrandBadge } from "../../components/catalog/StoreBrandBadge";
import {
  CATEGORY_KEYS,
  ProductCategory,
  categoryClass,
  type CategoryKey,
} from "../../components/CategoryChip";
import { type FocusOnClose } from "../../components/Dialog";
import { Drawer } from "../../components/Drawer";
import { useNotice } from "../../components/Notice";
import {
  Alert,
  Button,
  EmptyState,
  Field,
  PageHeader,
  focusRing,
  tapTarget,
} from "../../components/ui";
import { moneyForQty } from "../../lib/decimal";
import { formatDate } from "../../lib/format";
import { usePageTitle } from "../../lib/usePageTitle";
import { useSearchText } from "../../lib/useSearchText";
import {
  attributesInput,
  piecesFit,
  ProductForm,
  emptyProductValues,
  validateProductValues,
  type ProductFormValues,
} from "./ProductForm";

const categoryLabel = (key: CategoryKey) => key[0].toUpperCase() + key.slice(1);

const isCategory = (value: string | null): value is CategoryKey =>
  CATEGORY_KEYS.includes(value as CategoryKey);
const muted = "text-neutral-600 dark:text-neutral-400";

/**
 * Products (docs/spec/10): search and the catalog first, creation in a drawer.
 * Search, the category, "Needs a photo" and "Show inactive" live in the URL, so Back
 * and a shared link keep them, and they filter on the server (D12).
 */
export function ProductsPage() {
  usePageTitle("Products");
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const rawCategory = params.get("category");
  const category: CategoryKey | "none" | null =
    rawCategory === "none" ? "none" : isCategory(rawCategory) ? rawCategory : null;
  const includeInactive = params.get("inactive") === "1";
  const noPhoto = params.get("no_photo") === "1";
  // Possible duplicates (2P), reached from the inbox row.
  const showDuplicates = params.get("duplicates") === "1";
  const presetId = params.get("ingredient_id") ?? undefined;

  const setParam = (key: string, value: string | null) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value) next.set(key, value);
        else next.delete(key);
        return next;
      },
      { replace: true },
    );

  // The field and ?q= stay in step (lib/useSearchText).
  const [text, setText] = useSearchText(q, (v) => setParam("q", v));

  const products = useProducts({ q, category, includeInactive, noPhoto });
  const items = products.data?.pages.flatMap((p) => p.items) ?? [];

  // Arriving from an ingredient's page opens the drawer with that ingredient.
  const [adding, setAdding] = useState(presetId !== undefined);
  // The drawer's cleanup is a passive effect, so it runs after the new row's ref
  // attaches; without this it would take focus straight back to "Add product".
  // Either the row or the Notice's action always takes focus, so nothing is left
  // unfocused by opting out (`useModal`).
  const returnFocus = useRef<FocusOnClose>(true);
  // Reset whenever the drawer opens: a dismissal must return focus to whatever
  // opened it, and "caller" from an earlier create would otherwise stand for the
  // rest of the page's life and leave a later Cancel or Escape focusing nothing.
  // In an effect rather than in an open handler, because ?new=1 opens the drawer
  // during render, where a ref must not be written.
  useEffect(() => {
    if (adding) returnFocus.current = true;
  }, [adding]);

  // The search palette's "Add …" action links here with ?new=1 (UI-2.9): the
  // drawer opens, and the parameter is consumed so Back does not reopen it.
  const askedToAdd = params.get("new") === "1";
  if (askedToAdd && !adding) setAdding(true);
  useEffect(() => {
    if (askedToAdd) setParam("new", null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [askedToAdd]);
  const closeDrawer = () => {
    setAdding(false);
    if (presetId) setParam("ingredient_id", null);
  };

  const notice = useNotice();
  // G10: the new row takes focus when it is in the list; otherwise the Notice
  // links to it and its link takes focus. A pasted page's fate is always said.
  //
  // Whether the row is in the list is read from the refetched data, which is a
  // fact; the focus itself is claimed by the row's own ref, which React runs
  // exactly when the element is in the DOM. Neither depends on the order the
  // two arrive in: if the id is set first the ref attaches as the row mounts,
  // and if the row renders first the ref attaches when the id changes.
  const [focusRowId, setFocusRowId] = useState<string | null>(null);
  const claimFocus = useCallback((element: HTMLAnchorElement | null) => {
    if (!element) return;
    element.focus();
    setFocusRowId(null);
  }, []);

  const onCreated = async (product: Product, pageNote?: string) => {
    returnFocus.current = "caller";
    closeDrawer();
    const { data } = await products.refetch();
    const inList = (data?.pages.flatMap((page) => page.items) ?? []).some(
      (p) => p.id === product.id,
    );
    if (inList) {
      setFocusRowId(product.id);
      if (pageNote) {
        notice.show({ tone: "success", message: `Added ${productTitle(product)}. ${pageNote}` });
      }
      return;
    }
    notice.show({
      tone: "success",
      message: `Added ${productTitle(product)}.${pageNote ? ` ${pageNote}` : ""}`,
      action: { label: "Open it", to: `/catalog/products/${product.id}` },
      focusAction: true,
    });
  };

  const filtered = q !== "" || category !== null || noPhoto;
  const clearFilters = () => {
    setText("");
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.delete("q");
        next.delete("category");
        next.delete("no_photo");
        return next;
      },
      { replace: true },
    );
  };

  return (
    <>
      <PageHeader
        title="Products"
        description="The packaged things vendors sell, each a form of one ingredient."
      >
        <Button onClick={() => setAdding(true)}>Add product</Button>
      </PageHeader>

      {showDuplicates ? <DuplicatePairs onClose={() => setParam("duplicates", null)} /> : null}

      <div className="mb-4 flex flex-col gap-3">
        <label htmlFor="product-filter" className="sr-only">
          Search products
        </label>
        <input
          id="product-filter"
          type="text"
          enterKeyHint="search"
          autoComplete="off"
          maxLength={200}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Search by name, brand, ingredient or barcode"
          className={`min-h-12 w-full rounded-lg border border-neutral-300 bg-white px-4 text-base dark:border-neutral-700 dark:bg-neutral-900 ${focusRing}`}
        />
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div role="group" aria-label="Category" className="flex flex-wrap gap-1">
            <button
              type="button"
              aria-pressed={category === null}
              onClick={() => setParam("category", null)}
              className={`inline-flex min-h-11 min-w-11 items-center justify-center rounded-full px-3 text-sm lg:min-h-9 ${focusRing} ${
                category === null
                  ? "bg-neutral-800 font-medium text-white dark:bg-neutral-200 dark:text-neutral-900"
                  : "text-neutral-700 hover:bg-neutral-200 dark:text-neutral-300 dark:hover:bg-neutral-800"
              }`}
            >
              All
            </button>
            {CATEGORY_KEYS.map((key) => (
              <button
                key={key}
                type="button"
                aria-pressed={category === key}
                onClick={() => setParam("category", category === key ? null : key)}
                className={`inline-flex min-h-11 items-center rounded-full px-0.5 lg:min-h-9 ${focusRing}`}
              >
                <span
                  className={`${categoryClass(key)} cat-chip ${
                    category === key
                      ? "outline-2 outline-offset-1 outline-neutral-800 dark:outline-neutral-200"
                      : ""
                  }`}
                >
                  {categoryLabel(key)}
                </span>
              </button>
            ))}
            {/* Products whose ingredient has no category yet: the ones to label. */}
            <button
              type="button"
              aria-pressed={category === "none"}
              onClick={() => setParam("category", category === "none" ? null : "none")}
              className={`inline-flex min-h-11 items-center rounded-full px-3 text-sm lg:min-h-9 ${focusRing} ${
                category === "none"
                  ? "bg-neutral-800 font-medium text-white dark:bg-neutral-200 dark:text-neutral-900"
                  : "border border-dashed border-neutral-400 text-neutral-700 hover:bg-neutral-200 dark:border-neutral-600 dark:text-neutral-300 dark:hover:bg-neutral-800"
              }`}
            >
              No category
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-x-4">
            {/* Products with no main photo yet: the ones still to photograph. */}
            <label className="inline-flex min-h-11 items-center gap-2 text-sm lg:min-h-9">
              <input
                type="checkbox"
                checked={noPhoto}
                onChange={(e) => setParam("no_photo", e.target.checked ? "1" : null)}
                className={`size-4 ${focusRing}`}
              />
              Needs a photo
            </label>
            <label className="inline-flex min-h-11 items-center gap-2 text-sm lg:min-h-9">
              <input
                type="checkbox"
                checked={includeInactive}
                onChange={(e) => setParam("inactive", e.target.checked ? "1" : null)}
                className={`size-4 ${focusRing}`}
              />
              Show inactive
            </label>
          </div>
        </div>
      </div>

      {products.isPending ? (
        <p role="status" className={`text-sm ${muted}`}>
          Loading…
        </p>
      ) : products.isError ? (
        <Alert tone="error">{errorMessage(products.error)}</Alert>
      ) : items.length === 0 ? (
        filtered ? (
          <EmptyState
            title={
              // The No category filter alone, with nothing in it, is good news (issue 247).
              category === "none" && !q && !noPhoto
                ? "Every product has a category"
                : `No products match${q ? ` ‘${q}’` : ""}${category === "none" ? " without a category" : category ? ` in ${categoryLabel(category)}` : ""}${noPhoto ? " that need a photo" : ""}`
            }
            action={
              <Button variant="secondary" onClick={clearFilters}>
                Clear filters
              </Button>
            }
          />
        ) : (
          <EmptyState
            title="Add your first product"
            action={<Button onClick={() => setAdding(true)}>Add product</Button>}
          >
            Products are the packaged forms of ingredients that vendors sell.
          </EmptyState>
        )
      ) : (
        <section className="rounded-lg border border-neutral-200 bg-white dark:border-neutral-800 dark:bg-neutral-900">
          <div className="overflow-x-auto">
            <ProductTable items={items} focusRowId={focusRowId} claimFocus={claimFocus} />
          </div>
          {products.hasNextPage ? (
            <div className="border-t border-neutral-200 p-3 dark:border-neutral-800">
              <Button
                variant="secondary"
                disabled={products.isFetchingNextPage}
                onClick={() => products.fetchNextPage()}
              >
                {products.isFetchingNextPage ? "Loading…" : "Load more"}
              </Button>
            </div>
          ) : null}
        </section>
      )}

      {adding ? (
        <AddProductDrawer
          presetId={presetId}
          onClose={closeDrawer}
          onCreated={onCreated}
          returnFocus={returnFocus}
        />
      ) : null}
    </>
  );
}

function ProductTable({
  items,
  focusRowId,
  claimFocus,
}: {
  items: ProductListItem[];
  /** The row to focus as it mounts (G10); the page decides which from its data. */
  focusRowId: string | null;
  claimFocus: (element: HTMLAnchorElement | null) => void;
}) {
  const th = `px-4 py-2 text-left text-xs font-semibold ${muted}`;
  return (
    <table aria-label="Products" className="w-full min-w-[44rem] text-sm">
      <thead className="border-b border-neutral-200 dark:border-neutral-800">
        <tr>
          <th scope="col" className={th}>
            Product
          </th>
          <th scope="col" className={th}>
            Ingredient
          </th>
          <th scope="col" className={th}>
            Pack
          </th>
          <th scope="col" className={th}>
            Quality
          </th>
          <th scope="col" className={th}>
            Last paid
          </th>
        </tr>
      </thead>
      <tbody className="divide-y divide-neutral-200 dark:divide-neutral-800">
        {items.map((p) => (
          <tr key={p.id}>
            <td className="px-4 py-2 align-top">
              <div className="flex items-start gap-3">
                <ProductThumb
                  name={p.name}
                  photo={p.photo}
                  categoryKey={p.ingredient.category_key}
                />
                <div className="min-w-0">
                  <Link
                    id={`product-row-${p.id}`}
                    ref={p.id === focusRowId ? claimFocus : undefined}
                    to={`/catalog/products/${p.id}`}
                    className={`${tapTarget} rounded-sm font-medium underline-offset-2 hover:underline ${focusRing}`}
                  >
                    {p.name}
                  </Link>
                  {p.active ? null : (
                    <>
                      {" "}
                      <Badge tone="warn">inactive</Badge>
                    </>
                  )}
                  {p.brand ? <span className={`block ${muted}`}>{p.brand}</span> : null}
                  {p.house_brand ? (
                    <span className="mt-0.5 block">
                      <StoreBrandBadge brand={p.house_brand} compact />
                    </span>
                  ) : null}
                </div>
              </div>
            </td>
            <td className="px-4 py-2 align-top">
              <span className="block">{p.ingredient.name}</span>
              <ProductCategory
                category={p.ingredient.category}
                categoryKey={p.ingredient.category_key}
              />
            </td>
            <td className="px-4 py-2 align-top tabular-nums">
              {formatPack(p.pack_qty, p.pack_unit, p.pack_count, p.piece_name) || "—"}
            </td>
            <td className="px-4 py-2 align-top">
              <QualityStars rating={p.quality_rating} />
            </td>
            <td className="px-4 py-2 align-top">
              {p.last_paid ? (
                <>
                  <span className="block tabular-nums">
                    {moneyForQty(p.last_paid.price, p.last_paid.qty, p.last_paid.unit)}
                  </span>
                  <span className={`block ${muted}`}>
                    {p.last_paid.vendor_name} · {formatDate(p.last_paid.paid_at)}
                  </span>
                </>
              ) : (
                <span aria-label="Never paid">—</span>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function AddProductDrawer({
  returnFocus,
  presetId,
  onClose,
  onCreated,
}: {
  /** Set to "caller" by the page, which focuses the new row itself (G10). */
  returnFocus: RefObject<FocusOnClose>;
  presetId: string | undefined;
  onClose: () => void;
  onCreated: (product: Product, pageNote?: string) => void;
}) {
  // When arriving from an ingredient page, preselect that ingredient once it loads.
  const preset = useIngredient(presetId);
  const presetSummary: IngredientSummary | null = preset.data
    ? ingredientSummary(preset.data)
    : null;
  if (presetId && preset.isPending) {
    return (
      <Drawer
        title="Add product"
        thing="product"
        dirty={false}
        onClose={onClose}
        returnFocus={returnFocus}
        formId="add-product"
        primaryLabel="Add product"
        busy
      >
        <p role="status" className={`text-sm ${muted}`}>
          Loading ingredient…
        </p>
      </Drawer>
    );
  }
  return (
    <AddProductForm
      initialIngredient={presetSummary ? { kind: "existing", ingredient: presetSummary } : null}
      onClose={onClose}
      onCreated={onCreated}
      returnFocus={returnFocus}
    />
  );
}

function AddProductForm({
  initialIngredient,
  onClose,
  onCreated,
  returnFocus,
}: {
  initialIngredient: IngredientChoice | null;
  onClose: () => void;
  onCreated: (product: Product, pageNote?: string) => void;
  /** Set to "caller" by the page, which focuses the new row itself (G10). */
  returnFocus: RefObject<FocusOnClose>;
}) {
  const create = useCreateProduct();
  const units = useUnits();
  const helper = useProductsHelper();
  const [initial] = useState(() => emptyProductValues(initialIngredient));
  const [values, setValues] = useState<ProductFormValues>(initial);
  const [invalid, setInvalid] = useState<string | null>(null);
  // What was last sent, to send again with "Create anyway" (issue 348).
  const [lastInput, setLastInput] = useState<ProductCreateInput | null>(null);
  const navigate = useNavigate();
  // A half-typed ingredient search is typed input too (D5).
  const [ingredientText, setIngredientText] = useState("");
  // A web address to start from (2M, PD20); a pasted one counts as typed input.
  const [address, setAddress] = useState("");
  const [fromAddress, setFromAddress] = useState<{
    name: string | null;
    item: string | null;
    known: KnownProduct | null;
  } | null>(null);
  // Typed input, not a preselected ingredient, is what closing must ask about.
  const dirty =
    JSON.stringify(values) !== JSON.stringify(initial) ||
    ingredientText.trim() !== "" ||
    address.trim() !== "";

  const readAddress = async (raw: string) => {
    const url = raw.trim();
    if (!/^https?:\/\//i.test(url)) return;
    try {
      const found = await api<{
        title: string | null;
        item_number: string | null;
        known?: KnownProduct | null;
      }>("/product-captures/address", {
        method: "POST",
        body: { page_url: url },
      });
      setFromAddress({ name: found.title, item: found.item_number, known: found.known ?? null });
      if (found.title && !values.name.trim()) setValues((v) => ({ ...v, name: found.title ?? "" }));
    } catch {
      setFromAddress(null);
    }
  };
  const nameFromAddress =
    fromAddress?.name && values.name === fromAddress.name ? "From the address" : undefined;

  const onSubmit = () => {
    const problem = validateProductValues(values);
    setInvalid(problem);
    if (problem || !values.ingredient) return;

    const input: ProductCreateInput = {
      name: values.name.trim(),
      ...choiceInput(values.ingredient),
    };
    if (values.brand.trim()) input.brand = values.brand.trim();
    if (values.pack_qty.trim()) {
      input.pack_qty = values.pack_qty.trim();
      input.pack_unit = values.pack_unit;
      if (values.pack_count.trim() && piecesFit(values.pack_unit, units.data ?? [])) {
        input.pack_count = Number(values.pack_count.trim());
        if (values.piece_name.trim()) input.piece_name = values.piece_name.trim();
      }
    }
    if (values.barcode.trim()) input.barcode = values.barcode.trim();
    if (values.barcode_symbology) input.barcode_symbology = values.barcode_symbology;
    if (values.quality_rating !== null) input.quality_rating = values.quality_rating;
    if (values.notes.trim()) input.notes = values.notes.trim();
    if (values.density_override.trim()) {
      input.density_override = values.density_override.trim();
      input.density_override_source = values.density_override_source;
    }
    send({ ...input, ...attributesInput(values) });
  };

  const send = (input: ProductCreateInput & { allow_duplicate?: boolean }) => {
    setLastInput(input);
    const page = address.trim();
    create.mutate(input, {
      onSuccess: async (product) => {
        if (!page || !helper.data?.configured) {
          onCreated(product);
          return;
        }
        // The lookup helper reads the page; what it finds waits on Home as a product update.
        try {
          await api(`/products/${product.id}/look-up`, {
            method: "POST",
            body: { page_url: page },
          });
          onCreated(
            product,
            "The lookup helper will read its page; what it finds will wait on Home for review.",
          );
        } catch (error) {
          onCreated(product, `Its page was not sent to the lookup helper: ${errorMessage(error)}`);
        }
      },
    });
  };

  return (
    <Drawer
      title="Add product"
      thing="product"
      returnFocus={returnFocus}
      dirty={dirty}
      onClose={onClose}
      formId="add-product"
      primaryLabel="Add product"
      busy={create.isPending}
      busyLabel="Adding…"
    >
      <ProductForm
        layout="drawer"
        formId="add-product"
        onIngredientText={setIngredientText}
        idPrefix="new-product"
        heading="Add product"
        mode="create"
        values={values}
        onChange={setValues}
        onSubmit={onSubmit}
        invalid={invalid}
        error={otherError(create.error)}
        notice={
          <RefusedCreate
            error={create.error}
            sent={lastInput}
            busy={create.isPending}
            onUse={(p) => void navigate(`/catalog/products/${p.id}`)}
            resend={send}
          />
        }
        busy={create.isPending}
        submitLabel="Add product"
        busyLabel="Adding…"
        nameHint={nameFromAddress}
        lead={
          <div className="flex flex-col gap-1">
            <Field
              id="new-product-address"
              label="Web address (optional)"
              type="url"
              inputMode="url"
              autoComplete="off"
              placeholder="https://"
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              onBlur={(e) => void readAddress(e.target.value)}
              onPaste={(e) => void readAddress(e.clipboardData.getData("text"))}
            />
            {address.trim() && fromAddress?.known ? (
              <Alert tone="info">
                Already in your catalog: {/* A new tab, so the drawer's typed input isn't lost. */}
                <a
                  href={`/catalog/products/${fromAddress.known.product_id}`}
                  target="_blank"
                  rel="noreferrer"
                  className={`rounded-sm font-medium underline ${focusRing}`}
                >
                  {fromAddress.known.name}
                </a>
                .
              </Alert>
            ) : null}
            {address.trim() ? (
              <p className={`text-xs ${muted}`}>
                {fromAddress?.item ? `Item number ${fromAddress.item} · From the address. ` : ""}
                {helper.data?.configured
                  ? "Saving asks the lookup helper to read this page. What it finds waits on Home for review."
                  : "This page can't be read from here. Use Save to Kitchen ERP on the page."}
              </p>
            ) : null}
          </div>
        }
      />
    </Drawer>
  );
}
