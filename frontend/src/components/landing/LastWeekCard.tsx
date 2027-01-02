import { Link } from "react-router";
import { useLastWeek } from "../../api/priceChanges";
import { LoadFailed } from "../LoadFailed";
import { PriceChangeRows } from "../pricebook/PriceChangeRows";
import { focusRing, sectionHeading, tapTarget } from "../ui";

/**
 * Home's weekly summary (22, UI-11): for now one fact, the biggest rise last week on
 * something bought often. Receipts filed for you join it once that is built (2Z).
 * Nothing shows when nothing rose, or while it is still asking; an error says so.
 */
export function LastWeekCard() {
  const last = useLastWeek();
  const rise = last.data?.rise;
  if (!last.isError && !rise) return null;
  return (
    <section aria-labelledby="last-week">
      <h2 id="last-week" className={`${sectionHeading} mb-3`}>
        Last week
      </h2>
      {last.isError ? (
        <LoadFailed query={last} what="last week's prices" />
      ) : rise ? (
        <>
          <p className="mb-2 text-sm text-neutral-600 dark:text-neutral-400">
            The biggest price rise on something you buy often.
          </p>
          <PriceChangeRows label="Last week's biggest rise" items={[rise]} />
          <Link
            to="/shop/price-changes"
            className={`${tapTarget} mt-2 rounded-sm text-sm underline ${focusRing}`}
          >
            All price changes
          </Link>
        </>
      ) : null}
    </section>
  );
}
