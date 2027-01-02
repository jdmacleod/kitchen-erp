import { useId } from "react";
import { useVendors } from "../../api/geo";
import type { MakerPage } from "../../api/proposals";
import { showPrice } from "../../pages/catalog/reviewValues";
import { focusRing } from "../ui";

/** What the maker sells it for, with nothing to record, and the store it is bought at
 * (04, 2M; issue 683). Nothing for any other page. */
export function MakerSection({
  maker,
  storeId,
  onStore,
  readOnly,
  headingClass,
}: {
  maker?: MakerPage | null;
  storeId: string | null;
  onStore: (id: string | null) => void;
  readOnly: boolean;
  headingClass: string;
}) {
  const id = useId();
  const vendors = useVendors("", false, Boolean(maker));
  if (!maker) return null;
  const stores = vendors.data ?? [];
  // The offered store is listed at once, and also when it is no longer active.
  const offered = maker.bought_at;
  const extra = offered && !stores.some((v) => v.id === offered.id) ? [offered] : [];
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3 text-sm">
      <h2 id={id} className={headingClass}>
        Price and store
      </h2>
      {maker.price ? (
        <p>
          {maker.name} sells it for {showPrice(maker.price)}. This is kept for reference and is
          never compared with your stores&rsquo; prices.
        </p>
      ) : null}
      <label className="flex flex-col gap-1">
        Where do you buy it? (optional)
        <select
          value={storeId ?? ""}
          disabled={readOnly}
          onChange={(e) => onStore(e.target.value || null)}
          className={`min-h-11 rounded-md border border-neutral-300 bg-white px-2 lg:min-h-9 dark:border-neutral-700 dark:bg-neutral-900 ${focusRing}`}
        >
          <option value="">No store</option>
          {[...extra, ...stores].map((v) => (
            <option key={v.id} value={v.id}>
              {v.name}
            </option>
          ))}
        </select>
        <span className="text-xs text-neutral-600 dark:text-neutral-400">
          No price is recorded. Prices come from your receipts.
        </span>
      </label>
    </section>
  );
}
