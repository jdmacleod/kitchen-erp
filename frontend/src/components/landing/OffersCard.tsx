import { Link } from "react-router";
import { errorMessage } from "../../api/client";
import { useCurrentOffers, type CurrentOffer } from "../../api/flyerOffers";
import { formatCalendarDate } from "../../lib/format";
import { useCurrentKitchen } from "../../lib/kitchen";
import { distinctDeals, offerPriceText, type Deal } from "../../lib/offers";
import { AddOfferToList } from "../plan/AddOfferToList";
import { Alert, focusRing, sectionHeading, tapTarget } from "../ui";

/**
 * Home's "This week's offers" (18, 2X; UI-9.1): the current kitchen's linked offers,
 * grouped by store, each linking to its product and able to add it to the list. Hidden while there are none, and
 * while it is still asking; an error shows as an error.
 */
export function OffersCard() {
  const { current } = useCurrentKitchen();
  const offers = useCurrentOffers(current?.id);

  if (offers.isError) {
    return (
      <section aria-labelledby="this-weeks-offers">
        <h2 id="this-weeks-offers" className={sectionHeading}>
          This week&apos;s offers
        </h2>
        <Alert tone="error" className="mt-2">
          {errorMessage(offers.error)}
        </Alert>
      </section>
    );
  }
  if (!offers.data?.length) return null;

  const stores = new Map<string, { name: string; deals: Deal<CurrentOffer>[] }>();
  for (const deal of distinctDeals(offers.data, (o) => `${o.vendor.id}:${o.product.id}`)) {
    const { vendor } = deal.offer;
    const store = stores.get(vendor.id) ?? { name: vendor.name, deals: [] };
    store.deals.push(deal);
    stores.set(vendor.id, store);
  }

  return (
    <section aria-labelledby="this-weeks-offers">
      <h2 id="this-weeks-offers" className={sectionHeading}>
        This week&apos;s offers
      </h2>
      {[...stores.entries()].map(([id, store]) => (
        <section key={id} aria-label={store.name} className="mt-3">
          <h3 className="text-sm font-medium">{store.name}</h3>
          <ul className="mt-1">
            {store.deals.map(({ offer, locations }) => (
              <li
                key={offer.id}
                className="border-t border-neutral-200 py-1.5 text-sm first:border-t-0 dark:border-neutral-800"
              >
                <div className="flex items-baseline justify-between gap-x-3">
                  <Link
                    to={`/catalog/products/${offer.product.id}`}
                    className={`${tapTarget} min-w-0 flex-1 rounded-sm underline-offset-2 hover:underline ${focusRing}`}
                  >
                    {offer.product.name}
                  </Link>
                  <span className="text-right tabular-nums">{offerPriceText(offer)}</span>
                </div>
                <div className="flex flex-wrap items-center gap-x-3 text-xs text-neutral-600 dark:text-neutral-400">
                  {locations ? <span>at {locations.join(", ")}</span> : null}
                  <span>through {formatCalendarDate(offer.valid_to)}</span>
                  {current ? (
                    <span className="ml-auto">
                      <AddOfferToList
                        key={current.id}
                        homeBaseId={current.id}
                        product={offer.product}
                      />
                    </span>
                  ) : null}
                </div>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </section>
  );
}
