import { useState } from "react";
import { Link, useParams } from "react-router";
import {
  catalogErrorMessage,
  productTitle,
  trimDecimal,
  useConfirmDensityOverride,
  useProduct,
  useSetProductActive,
  useUnits,
  useUpdateProduct,
  type Product,
  type ProductUpdateInput,
} from "../../api/catalog";
import { errorMessage, isApiError } from "../../api/client";
import { ClipMatchesCard } from "../../components/catalog/ClipMatchesCard";
import { Badge, ConfirmedBadge } from "../../components/catalog/fields";
import { MakerPagesCard } from "../../components/catalog/MakerPagesCard";
import { ProductCategoryCard } from "../../components/catalog/ProductCategoryCard";
import { ProductCodesCard } from "../../components/catalog/ProductCodesCard";
import { ProductLookUpCard } from "../../components/catalog/ProductLookUpCard";
import { ProductMergePanel } from "../../components/catalog/ProductMergePanel";
import { ProductLabelsCard, ProductPhotosCard } from "../../components/catalog/ProductPhotosCard";
import { StoreBrandBadge } from "../../components/catalog/StoreBrandBadge";
import { CategoryChip } from "../../components/CategoryChip";
import { MoreActionsDialog, type MoreAction } from "../../components/MoreActionsDialog";
import { useNotice } from "../../components/Notice";
import { AddItemToListPanel } from "../../components/plan/AddToListPanel";
import { PriceRecords } from "../../components/pricebook/PriceRecords";
import { ProductPrices } from "../../components/pricebook/ProductPrices";
import {
  Alert,
  Button,
  Card,
  EmptyState,
  PageHeader,
  focusRing,
  sectionHeading,
} from "../../components/ui";
import { formatDateTime } from "../../lib/format";
import { usePlanBuilt } from "../../lib/kitchen";
import { attributesToSend, sameAttributes } from "../../lib/productAttributes";
import { LG_QUERY, useMediaQuery } from "../../lib/useMediaQuery";
import { usePageTitle } from "../../lib/usePageTitle";
import {
  piecesFit,
  ProductForm,
  productValues,
  validateProductValues,
  type ProductFormValues,
} from "./ProductForm";

export function ProductDetailPage() {
  const { id } = useParams<{ id: string }>();
  const product = useProduct(id);
  usePageTitle(product.data ? productTitle(product.data) : "Product");

  if (product.isPending) {
    return (
      <>
        <PageHeader title="Product" />
        <p role="status" className="text-sm text-neutral-600 dark:text-neutral-400">
          Loading…
        </p>
      </>
    );
  }
  if (product.isError) {
    const missing = isApiError(product.error) && product.error.status === 404;
    return (
      <>
        <PageHeader title="Product" />
        {missing ? (
          <EmptyState title="No such product">
            <Link to="/catalog/products" className={`rounded-md underline ${focusRing}`}>
              Back to products
            </Link>
          </EmptyState>
        ) : (
          <Alert tone="error">{errorMessage(product.error)}</Alert>
        )}
      </>
    );
  }
  return <ProductDetail product={product.data} />;
}

function ProductDetail({ product }: { product: Product }) {
  const setActive = useSetProductActive(product.id);
  const confirmDensity = useConfirmDensityOverride(product.id);
  const notice = useNotice();
  const [merging, setMerging] = useState(false);
  const [more, setMore] = useState(false);
  const plan = usePlanBuilt();
  const [addingToList, setAddingToList] = useState(false);
  // Below 1024px the secondary actions share one "More actions" sheet (design D15).
  const wide = useMediaQuery(LG_QUERY);
  const merged = Boolean(product.merged_into);
  const actions: MoreAction[] = merged
    ? []
    : [
        { label: "Merge into…", open: () => setMerging(true), disabled: merging },
        {
          label: setActive.isPending ? "Saving…" : product.active ? "Deactivate" : "Activate",
          open: () => setActive.mutate(!product.active),
          variant: product.active ? ("danger" as const) : ("secondary" as const),
          disabled: setActive.isPending,
        },
      ];

  return (
    <>
      <PageHeader title={productTitle(product)}>
        <div className="flex flex-wrap gap-2">
          {plan && !merged && product.active ? (
            <Button
              variant="secondary"
              aria-expanded={addingToList}
              onClick={() => setAddingToList((open) => !open)}
            >
              Add to list
            </Button>
          ) : null}
          {actions.length === 0 ? null : wide ? (
            actions.map((a) => (
              <Button
                key={a.label}
                variant={a.variant ?? "secondary"}
                disabled={a.disabled}
                onClick={a.open}
              >
                {a.label}
              </Button>
            ))
          ) : (
            <Button variant="secondary" onClick={() => setMore(true)} aria-haspopup="dialog">
              More actions
            </Button>
          )}
        </div>
      </PageHeader>
      {more ? (
        <MoreActionsDialog
          actions={actions.map((a) => ({
            ...a,
            open: () => {
              setMore(false);
              a.open();
            },
          }))}
          onClose={() => setMore(false)}
        />
      ) : null}
      <div className="flex flex-col gap-6">
        {product.merged_into ? <MergedInto survivorId={product.merged_into} /> : null}
        {addingToList ? (
          <AddItemToListPanel
            kind="product"
            target={{ id: product.id, name: productTitle(product) }}
            onClose={() => setAddingToList(false)}
          />
        ) : null}
        {merging ? (
          <ProductMergePanel
            product={product}
            onCancel={() => setMerging(false)}
            onMerged={(done) => {
              setMerging(false);
              notice.show({
                tone: "success",
                message: `Merged into ${done.survivor_name}.`,
                action: {
                  label: `Open ${done.survivor_name}`,
                  to: `/catalog/products/${done.survivor_id}`,
                },
                focusAction: true,
              });
            }}
          />
        ) : null}
        <p className="flex flex-wrap items-center gap-2 text-sm text-neutral-700 dark:text-neutral-300">
          <Link to="/catalog/products" className={`rounded-sm underline ${focusRing}`}>
            All products
          </Link>
          <span aria-hidden="true">·</span>
          <span>
            Ingredient{" "}
            <Link
              to={`/catalog/ingredients/${product.ingredient.id}`}
              className={`rounded-sm font-medium underline ${focusRing}`}
            >
              {product.ingredient.name}
            </Link>{" "}
            <CategoryChip
              category={product.ingredient.category}
              categoryKey={product.ingredient.category_key}
            />
          </span>
          <StoreBrandBadge brand={product.house_brand} />
          <span aria-hidden="true">·</span>
          <span>
            Created <time dateTime={product.created_at}>{formatDateTime(product.created_at)}</time>
          </span>
          {product.active ? <Badge tone="good">active</Badge> : <Badge tone="warn">inactive</Badge>}
        </p>
        {setActive.isError ? (
          <Alert tone="error">{catalogErrorMessage(setActive.error)}</Alert>
        ) : null}

        <ProductPhotosCard product={product} />
        <ProductLookUpCard product={product} />
        <ProductLabelsCard product={product} />

        {product.density_override !== null ? (
          <Card>
            <h2 className={`${sectionHeading} mb-1`}>Density override</h2>
            <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
              <p data-testid="density-override-summary">
                <span className="font-medium">{trimDecimal(product.density_override)} g/ml</span>
                <span className="text-neutral-600 dark:text-neutral-400">
                  {" "}
                  · {product.density_override_source}
                </span>{" "}
                <ConfirmedBadge confirmed={product.density_override_confirmed} />
              </p>
              {product.density_override_confirmed ? null : (
                <Button
                  variant="secondary"
                  disabled={confirmDensity.isPending}
                  onClick={() => confirmDensity.mutate()}
                >
                  {confirmDensity.isPending ? "Confirming…" : "Confirm density override"}
                </Button>
              )}
            </div>
            {confirmDensity.isError ? (
              <Alert tone="error" className="mt-2">
                {catalogErrorMessage(confirmDensity.error)}
              </Alert>
            ) : null}
          </Card>
        ) : null}

        {merged ? null : <ClipMatchesCard productId={product.id} />}
        {merged ? null : <MakerPagesCard productId={product.id} />}
        <ProductCategoryCard product={product} />
        {merged ? null : <ProductCodesCard productId={product.id} />}
        <ProductPrices product={product} />
        <PriceRecords productId={product.id} />

        <Card>
          <EditProductForm key={product.updated_at} product={product} />
        </Card>
      </div>
    </>
  );
}

/** A merged product's page says where it went; its old links still land here (issue 179). */
function MergedInto({ survivorId }: { survivorId: string }) {
  const survivor = useProduct(survivorId);
  const name = survivor.data ? productTitle(survivor.data) : "another product";
  return (
    <Alert tone="info">
      Merged into{" "}
      <Link
        to={`/catalog/products/${survivorId}`}
        className={`rounded-sm font-medium underline ${focusRing}`}
      >
        {name}
      </Link>
      . Its prices, codes, photos and receipt wordings are there now.
    </Alert>
  );
}

function EditProductForm({ product }: { product: Product }) {
  const update = useUpdateProduct(product.id);
  const units = useUnits();
  const [values, setValues] = useState<ProductFormValues>(() => productValues(product));
  const [invalid, setInvalid] = useState<string | null>(null);
  const notice = useNotice();
  const saved = () => notice.show({ tone: "success", message: "Saved." });

  const onSubmit = () => {
    const problem = validateProductValues(values, product.barcode);
    setInvalid(problem);
    if (problem || !values.ingredient || values.ingredient.kind !== "existing") return;

    const input: ProductUpdateInput = {};
    if (values.ingredient.ingredient.id !== product.ingredient.id)
      input.ingredient_id = values.ingredient.ingredient.id;
    const brand = values.brand.trim() || null;
    if (brand !== product.brand) input.brand = brand;
    if (values.name.trim() !== product.name) input.name = values.name.trim();

    const qty = values.pack_qty.trim();
    if (qty === "" && product.pack_qty !== null) input.clear_pack = true;
    else if (qty !== "" && (qty !== product.pack_qty || values.pack_unit !== product.pack_unit)) {
      input.pack_qty = qty;
      input.pack_unit = values.pack_unit;
    }

    // Pieces go with a weighed or measured pack; a hidden field sends nothing.
    const count = piecesFit(values.pack_unit, units.data ?? []) ? values.pack_count.trim() : "";
    const pieceName = values.piece_name.trim().toLowerCase();
    if (count === "" && (product.pack_count ?? null) !== null && !input.clear_pack)
      input.clear_pieces = true;
    else if (
      count !== "" &&
      (Number(count) !== product.pack_count || pieceName !== (product.piece_name ?? ""))
    ) {
      input.pack_count = Number(count);
      if (pieceName) input.piece_name = pieceName;
    }

    const barcode = values.barcode.trim();
    if (barcode === "" && product.barcode !== null) input.clear_barcode = true;
    else if (barcode !== "" && barcode !== product.barcode) {
      input.barcode = barcode;
      if (values.barcode_symbology) input.barcode_symbology = values.barcode_symbology;
    }

    if (values.quality_rating !== product.quality_rating)
      input.quality_rating = values.quality_rating;
    const notes = values.notes.trim() || null;
    if (notes !== product.notes) input.notes = notes;

    const density = values.density_override.trim();
    if (density === "" && product.density_override !== null) input.clear_density_override = true;
    else if (
      density !== "" &&
      (density !== product.density_override ||
        values.density_override_source !== product.density_override_source)
    ) {
      input.density_override = density;
      input.density_override_source = values.density_override_source;
    }

    // Every stored attribute starts in the form, so sending the set keeps what it doesn't show.
    const attributes = attributesToSend(values.attributes);
    if (!sameAttributes(attributes, product.attributes ?? {})) input.attributes = attributes;

    if (Object.keys(input).length === 0) {
      saved();
      return;
    }
    update.mutate(input, { onSuccess: saved });
  };

  return (
    <ProductForm
      idPrefix="edit-product"
      heading="Edit product"
      mode="edit"
      savedBarcode={product.barcode}
      values={values}
      onChange={(next) => {
        notice.dismiss();
        setValues(next);
      }}
      onSubmit={onSubmit}
      invalid={invalid}
      error={update.error}
      busy={update.isPending}
      submitLabel="Save changes"
      busyLabel="Saving…"
      densityHint={
        product.density_override !== null ? (
          <p className="text-xs text-neutral-600 dark:text-neutral-400">
            Clearing the value removes the override. A new value resets its confirmation.
          </p>
        ) : null
      }
    >
      <Button variant="secondary" onClick={() => setValues(productValues(product))}>
        Reset
      </Button>
    </ProductForm>
  );
}
