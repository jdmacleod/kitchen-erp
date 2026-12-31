import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { useUnits } from "../../api/catalog";
import { errorMessage } from "../../api/client";
import { useNeedsBridge } from "../../api/pricebook";
import { useUsdaReview } from "../../api/usdaReview";
import { useNotice } from "../../components/Notice";
import {
  Alert,
  EmptyState,
  PageHeader,
  secondaryLinkClass,
  sectionHeading,
} from "../../components/ui";
import { useHashScroll } from "../../lib/hashScroll";
import { usePageTitle } from "../../lib/usePageTitle";
import { BridgeTable } from "./BridgeTable";
import { UnconfirmedSection } from "./UnconfirmedSection";
import { UsdaReviewSection } from "./UsdaReviewSection";

/** Observations that could not be priced per canonical unit, and what each is missing. */
export function NeedsBridgePage() {
  usePageTitle("Needs a bridge");
  const list = useNeedsBridge();
  // Read from the cache the section above already fills; no second request.
  const usda = useUsdaReview();
  const items = list.data ?? [];
  const notice = useNotice();
  // The product whose pack is being set in place (issue 186); one at a time.
  const [editing, setEditing] = useState<string | null>(null);
  // The open "Measure in ml instead" (issue 358) or "Weigh one" (issue 357)
  // panel, as "ml:" or "weigh:" and the row's key; one at a time.
  const [panel, setPanel] = useState<string | null>(null);
  const packIds = items.filter((i) => i.status === "no_pack").map((i) => i.product.id);
  // The ones Home counts, then the rest, which nothing much waits on (issue 592).
  const worth = items.filter((i) => i.worth_doing !== false);
  const others = items.filter((i) => i.worth_doing === false);
  const units = useUnits().data ?? [];
  const counted = (unit: string | null) =>
    units.find((u) => u.code === unit)?.dimension === "count";
  const section = useRef<HTMLElement>(null);

  // Home's bridge row links to #products, past the USDA suggestions above: wait
  // for those, or this scroll is undone when they render (see useHashScroll).
  useHashScroll("#products", section, list.data !== undefined && !usda.isPending);

  // On a phone the table scrolls sideways, and "Set the pack" sits at its far
  // right; bring it back to the start so the editor and the product name show.
  useEffect(() => {
    if (!editing) return;
    const scroller = document.getElementById(`pack-row-${editing}`)?.closest(".overflow-x-auto");
    if (scroller) scroller.scrollLeft = 0;
  }, [editing]);

  // After a save, the next product waiting on a pack opens, so a batch can be
  // worked through from the keyboard without leaving the page.
  function saved(productId: string, title: string) {
    const rest = packIds.filter((id) => id !== productId);
    const next = rest[packIds.indexOf(productId)] ?? rest[0] ?? null;
    setEditing(next);
    notice.show({ tone: "success", message: `Saved the pack for ${title}.`, timeoutMs: 4000 });
  }

  const shared = { counted, editing, setEditing, panel, setPanel, onSaved: saved };

  return (
    <>
      <PageHeader
        title="Needs a bridge"
        description="Products whose prices can't be compared until they have a density, a measure or a pack size."
      />
      <UsdaReviewSection />
      <section
        id="products"
        ref={section}
        aria-labelledby="products-heading"
        className="scroll-mt-4"
      >
        <h2 id="products-heading" className={`${sectionHeading} mb-3`}>
          Products
        </h2>
        {list.isPending ? (
          <p role="status" className="text-sm text-neutral-600 dark:text-neutral-400">
            Loading…
          </p>
        ) : list.isError ? (
          <Alert tone="error">{errorMessage(list.error)}</Alert>
        ) : items.length === 0 ? (
          <EmptyState
            title="Every price is normalized"
            action={
              <Link to="/" className={secondaryLinkClass}>
                Back to Home
              </Link>
            }
          >
            Nothing is waiting on a density, a measure, or a pack size.
          </EmptyState>
        ) : (
          <div className="flex flex-col gap-6">
            {worth.length > 0 ? (
              <BridgeTable label="Needs a bridge" items={worth} {...shared} />
            ) : (
              <p className="text-sm text-neutral-600 dark:text-neutral-400">
                Nothing left that a recipe uses or that you buy often.
              </p>
            )}
            {others.length > 0 ? (
              <section aria-labelledby="others-heading">
                <h3 id="others-heading" className="mb-1 font-display text-lg font-semibold">
                  Others ({new Set(others.map((i) => i.product.id)).size})
                </h3>
                <p className="mb-3 text-sm text-neutral-600 dark:text-neutral-400">
                  In no recipe, and bought on one day or none in the last year. Home doesn&apos;t
                  count these.
                </p>
                <BridgeTable label="Others" items={others} {...shared} />
              </section>
            ) : null}
          </div>
        )}
      </section>
      <UnconfirmedSection above={!usda.isPending && !list.isPending} />
    </>
  );
}
