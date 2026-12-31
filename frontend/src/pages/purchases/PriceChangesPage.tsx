import { useRef } from "react";
import { Link, useSearchParams } from "react-router";
import { errorMessage } from "../../api/client";
import {
  usePriceChangeItems,
  usePriceChanges,
  usePriceChangeTrend,
  type ChangeFilters,
  type ChangeGroup,
  type PriceChanges,
  type StoreChoice,
} from "../../api/priceChanges";
import { SelectField } from "../../components/catalog/fields";
import { CpiContext } from "../../components/pricebook/CpiContext";
import { PriceChangeRows } from "../../components/pricebook/PriceChangeRows";
import { countOf, TrendChart } from "../../components/pricebook/PriceChangeTrend";
import { SegmentedControl } from "../../components/SegmentedControl";
import {
  Alert,
  Button,
  Card,
  EmptyState,
  PageHeader,
  focusRing,
  sectionHeading,
  secondaryLinkClass,
  tapTarget,
} from "../../components/ui";
import {
  boughtAgain,
  countedPurchases,
  footnote,
  groupLabel,
  storeSentence,
  totalSentence,
} from "../../lib/priceChangeWords";
import { usePageTitle } from "../../lib/usePageTitle";

const muted = "text-neutral-600 dark:text-neutral-400";
const GROUPS = Object.keys(groupLabel) as ChangeGroup[];

/**
 * Price changes (10, "Shop: price changes"; 20, 2Y-1): what the household bought again
 * in the last 12 months, against the time before. It looks back and is information, so
 * more and less are both neutral.
 */
export function PriceChangesPage() {
  usePageTitle("Price changes");
  const changes = usePriceChanges();
  return (
    <>
      <PageHeader
        title="Price changes"
        description="What you bought again in the last 12 months, compared with the time before."
      />
      {changes.isPending ? (
        <Loading />
      ) : changes.isError ? (
        <LoadError
          what="the price changes"
          error={changes.error}
          onRetry={() => void changes.refetch()}
        />
      ) : boughtAgain(changes.data.counts) === 0 ? (
        <div className="flex flex-col gap-8">
          <NothingYet body={changes.data} />
          {/* It looks back two years, so it can have bars when the last 12 months don't. */}
          <Trend />
        </div>
      ) : (
        <Changes body={changes.data} />
      )}
    </>
  );
}

function Loading() {
  return (
    <p role="status" className={`text-sm ${muted}`}>
      Loading…
    </p>
  );
}

function LoadError({
  what,
  error,
  onRetry,
}: {
  what: string;
  error: unknown;
  onRetry: () => void;
}) {
  return (
    <Alert tone="error">
      <span className="flex flex-wrap items-center justify-between gap-2">
        <span>
          Couldn&apos;t load {what}: {errorMessage(error)}
        </span>
        <Button variant="secondary" onClick={onRetry}>
          Try again
        </Button>
      </span>
    </Alert>
  );
}

function NothingYet({ body }: { body: PriceChanges }) {
  const { alcohol } = body.counts;
  return (
    <EmptyState
      title="Nothing bought again in the last 12 months."
      action={
        <Link to="/shop/purchases" className={secondaryLinkClass}>
          Go to Purchases
        </Link>
      }
    >
      A product shows here once two purchases of it are recorded.
      {alcohol > 0 ? ` Left out: ${alcohol} alcohol.` : ""}
    </EmptyState>
  );
}

/** The filters live in the URL, so a filtered list can be returned to with Back. */
function useFilters(): [ChangeFilters, (next: ChangeFilters) => void] {
  const [params, setParams] = useSearchParams();
  const group = GROUPS.find((g) => g === params.get("group"));
  const store = (["same", "other"] as const).find((s) => s === params.get("store"));
  const set = (next: ChangeFilters) =>
    setParams(
      (before) => {
        const after = new URLSearchParams(before);
        for (const key of ["group", "store"] as const) {
          const value = next[key];
          if (value) after.set(key, value);
          else after.delete(key);
        }
        return after;
      },
      { replace: true, preventScrollReset: true },
    );
  return [{ group, store }, set];
}

function Changes({ body }: { body: PriceChanges }) {
  const [filters, setFilters] = useFilters();
  const list = useRef<HTMLHeadingElement>(null);
  const show = (group: ChangeGroup) => {
    setFilters({ group });
    // The list is further down: focus scrolls to it, and a screen reader goes along.
    list.current?.focus();
  };
  const note = footnote(body);
  return (
    <div className="flex flex-col gap-8">
      <Summary body={body} onShow={show} />
      <CpiContext body={body} />
      {body.movers.length > 0 ? (
        <section aria-labelledby="movers-heading">
          <h2 id="movers-heading" className={`mb-3 ${sectionHeading}`}>
            What moved most
          </h2>
          <PriceChangeRows label="What moved most" items={body.movers} />
        </section>
      ) : null}
      <Trend />
      {body.counts.check > 0 ? <PricesToCheck count={body.counts.check} /> : null}
      <section aria-labelledby="all-heading">
        <h2
          id="all-heading"
          ref={list}
          tabIndex={-1}
          className={`mb-3 scroll-mt-20 rounded-sm ${sectionHeading} ${focusRing}`}
        >
          Everything bought again
        </h2>
        <FilterRow filters={filters} onChange={setFilters} />
        <ChangeList
          label="Everything bought again"
          filters={filters}
          empty={
            filters.group || filters.store
              ? "Nothing here with these filters."
              : "Everything bought again was last bought over two years before, too long ago to compare."
          }
        />
      </section>
      {note ? <p className={`text-sm ${muted}`}>{note}</p> : null}
    </div>
  );
}

function Summary({ body, onShow }: { body: PriceChanges; onShow: (group: ChangeGroup) => void }) {
  const { counts, total } = body;
  const counted = countedPurchases(counts);
  if (counted === 0) {
    return (
      <Card>
        <h2 className={sectionHeading}>Nothing to total yet</h2>
        <p className={`mt-1 text-sm ${muted}`}>
          Things were bought again, but none of the prices could be counted. The reasons are below.
        </p>
      </Card>
    );
  }
  const store = storeSentence(body);
  const count = (group: ChangeGroup, words: string) => (
    <button
      type="button"
      onClick={() => onShow(group)}
      className={`${tapTarget} rounded-sm text-blue-700 underline dark:text-blue-300 ${focusRing}`}
    >
      {counts[group]} {words}
    </button>
  );
  return (
    <Card>
      <h2 className="sr-only">Summary</h2>
      <p className="text-base">
        {counted} bought again: {count("more", "cost more")}, {count("same", "about the same")},{" "}
        {count("less", "cost less")}.
      </p>
      {total ? (
        <p className="mt-2 text-lg font-semibold">{totalSentence(total)}</p>
      ) : (
        <p className="mt-2 text-sm">
          Totals appear after {body.min_for_totals} repeat purchases. You have {counted}.
        </p>
      )}
      {store ? <p className={`mt-1 text-sm ${muted}`}>{store}</p> : null}
    </Card>
  );
}

/** By quarter (2Y-3). Left out until some quarter has enough purchases for a bar. */
function Trend() {
  const trend = usePriceChangeTrend();
  // Nothing while it loads either, so the heading never shows and then goes.
  if (trend.isPending) return null;
  // An error shows even over earlier figures too thin for a bar.
  if (!trend.isError && !trend.data.quarters.some((q) => countOf(q) >= trend.data.min_for_bar)) {
    return null;
  }
  return (
    <section aria-labelledby="trend-heading">
      <h2 id="trend-heading" className={`mb-3 ${sectionHeading}`}>
        By quarter
      </h2>
      {trend.isError ? (
        <LoadError what="the quarters" error={trend.error} onRetry={() => void trend.refetch()} />
      ) : (
        <Card>
          <TrendChart trend={trend.data} />
        </Card>
      )}
    </section>
  );
}

function PricesToCheck({ count }: { count: number }) {
  return (
    <section aria-labelledby="check-heading">
      <h2 id="check-heading" className={`mb-3 ${sectionHeading}`}>
        Prices to check
      </h2>
      <Alert tone="warn" className="mb-3">
        {count === 1
          ? "1 price more than doubled or halved. It's left out of the totals. If it is a mistake, correct the purchase."
          : `${count} prices more than doubled or halved. They're left out of the totals. If one is a mistake, correct the purchase.`}
      </Alert>
      <ChangeList
        label="Prices to check"
        filters={{ group: "check" }}
        empty="None left to check."
      />
    </section>
  );
}

function FilterRow({
  filters,
  onChange,
}: {
  filters: ChangeFilters;
  onChange: (next: ChangeFilters) => void;
}) {
  return (
    <div className="mb-3 flex flex-wrap items-end gap-3">
      <SelectField
        id="change-group"
        label="Show"
        value={filters.group ?? ""}
        onChange={(e) =>
          onChange({ ...filters, group: (e.target.value || undefined) as ChangeGroup | undefined })
        }
      >
        <option value="">All</option>
        {GROUPS.map((g) => (
          <option key={g} value={g}>
            {groupLabel[g]}
          </option>
        ))}
      </SelectField>
      <SegmentedControl<"all" | StoreChoice>
        label="Store"
        options={[
          { value: "all", label: "Any store" },
          { value: "same", label: "Same store" },
          { value: "other", label: "Another store" },
        ]}
        value={filters.store ?? "all"}
        onChange={(v) => onChange({ ...filters, store: v === "all" ? undefined : v })}
      />
    </div>
  );
}

function ChangeList({
  label,
  filters,
  empty,
}: {
  label: string;
  filters: ChangeFilters;
  empty: string;
}) {
  const changes = usePriceChangeItems(filters);
  if (changes.isPending) return <Loading />;
  const items = changes.data?.pages.flatMap((p) => p.items) ?? [];
  // Whatever failed says so, over the rows already here: a failed refresh of an empty
  // list must not read as an empty list.
  const failed = changes.isError ? (
    <LoadError
      what={changes.isFetchNextPageError ? "more" : "this list"}
      error={changes.error}
      onRetry={() =>
        void (changes.isFetchNextPageError ? changes.fetchNextPage() : changes.refetch())
      }
    />
  ) : null;
  if (items.length === 0) return failed ?? <p className={`text-sm ${muted}`}>{empty}</p>;
  return (
    <>
      <PriceChangeRows label={label} items={items} />
      {failed ? (
        <div className="mt-3">{failed}</div>
      ) : changes.hasNextPage ? (
        <div className="mt-3">
          <Button
            variant="secondary"
            disabled={changes.isFetchingNextPage}
            onClick={() => void changes.fetchNextPage()}
          >
            {changes.isFetchingNextPage ? "Loading…" : "Load more"}
          </Button>
        </div>
      ) : null}
    </>
  );
}
