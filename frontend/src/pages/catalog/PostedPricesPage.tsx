import { useId, useRef, useState } from "react";
import { Link } from "react-router";
import { errorMessage } from "../../api/client";
import { useLocations } from "../../api/geo";
import {
  useDecidePriceChanges,
  usePriceChangeRows,
  type PriceChangeReason,
  type PriceChangeRow,
  type PriceChangesDecided,
} from "../../api/proposals";
import { Badge } from "../../components/catalog/fields";
import { useNotice } from "../../components/Notice";
import {
  Alert,
  Button,
  Card,
  EmptyState,
  PageHeader,
  focusRing,
  secondaryLinkClass,
  sectionHeading,
} from "../../components/ui";
import { moneyForQty } from "../../lib/decimal";
import { formatDateTime } from "../../lib/format";
import { usePageTitle } from "../../lib/usePageTitle";

const muted = "text-neutral-600 dark:text-neutral-400";
const rowLink = `inline-flex min-h-11 items-center rounded-sm underline lg:min-h-0 ${focusRing}`;

const REASONS: Record<PriceChangeReason, string> = {
  much_higher: "More than 1.5 times the last price",
  much_lower: "Less than two thirds of the last price",
  different_unit: "Priced in a different unit than before",
  no_earlier_price: "No earlier price to compare with",
  no_store: "No store known: choose one",
};

const prices = (n: number) => `${n} ${n === 1 ? "price" : "prices"}`;
const keyOf = (r: PriceChangeRow) => `${r.product_id} ${r.vendor_id}`;
const nameOf = (r: PriceChangeRow) =>
  r.product_brand ? `${r.product_brand} ${r.product_name}` : r.product_name;

/** What a decision did: the count, then each one left out, by name and reason. */
function outcome(verb: string, { decided, skipped }: PriceChangesDecided, look: number): string {
  const said = [`${verb} ${prices(decided)}.`];
  if (skipped.length > 0) {
    const why = skipped.map((s) => `${s.product_name ?? "one no longer waiting"}: ${s.message}`);
    said.push(`${skipped.length} left out. ${why.join(" ")}`);
  }
  if (look > 0) said.push(`${look} ${look === 1 ? "is" : "are"} worth a look.`);
  return said.join(" ");
}

/**
 * Posted prices the lookup helper saw change (04, 2N; PR2, issue 591): the ordinary
 * ones recorded in one step, and each one worth a look decided by itself. Nothing is
 * recorded until a person says so.
 */
export function PostedPricesPage() {
  usePageTitle("Posted prices");
  const changes = usePriceChangeRows();
  const decide = useDecidePriceChanges();
  const notice = useNotice();
  const heading = useRef<HTMLDivElement>(null);
  // The stores a person chose, by row; the suggested one stands for the rest.
  const [stores, setStores] = useState<Record<string, string | undefined>>({});
  const rows = changes.data?.items ?? [];
  // The same price, only on or off sale since: apart from the real changes (issue 712).
  const label = rows.filter((r) => !r.price_changed);
  const moved = rows.filter((r) => r.price_changed);
  const ordinary = moved.filter((r) => r.reasons.length === 0);
  const look = moved.filter((r) => r.reasons.length > 0);
  const count = ordinary.reduce((n, r) => n + r.changes.length, 0);
  const storeOf = (r: PriceChangeRow) => stores[keyOf(r)] ?? r.vendor_location_id ?? "";
  const labelReady = label.filter((r) => storeOf(r) !== "");
  const labelCount = labelReady.reduce((n, r) => n + r.changes.length, 0);

  const run = (action: "record" | "reject", chosen: PriceChangeRow[], left: number) =>
    decide.mutate(
      {
        action,
        changes: chosen.flatMap((r) =>
          r.changes.map((c) => ({ id: c.id, vendor_location_id: storeOf(r) || null })),
        ),
      },
      {
        onSuccess: (done) => {
          notice.show({
            tone: done.skipped.length > 0 ? "info" : "success",
            message: outcome(action === "record" ? "Recorded" : "Rejected", done, left),
          });
          // The button pressed may be gone with its row.
          heading.current?.focus();
        },
      },
    );

  const list = (name: string, shown: PriceChangeRow[]) => (
    <ul aria-label={name} className="flex flex-col gap-3">
      {shown.map((r) => (
        <li key={keyOf(r)}>
          <Card>
            <Row
              row={r}
              store={storeOf(r)}
              busy={decide.isPending}
              onStore={(id) => setStores((s) => ({ ...s, [keyOf(r)]: id }))}
              onDecide={(action) => run(action, [r], look.filter((other) => other !== r).length)}
            />
          </Card>
        </li>
      ))}
    </ul>
  );

  return (
    <>
      <PageHeader
        title="Posted prices"
        description="Prices the lookup helper saw change on store pages. Nothing is recorded until you say so, and posted prices are not counted in cheapest."
      >
        {count > 0 ? (
          <Button disabled={decide.isPending} onClick={() => run("record", ordinary, look.length)}>
            {decide.isPending ? "Working…" : `Record ${prices(count)}`}
          </Button>
        ) : null}
      </PageHeader>
      <div ref={heading} tabIndex={-1} className="flex flex-col gap-6 outline-none">
        {decide.isError ? <Alert tone="error">{errorMessage(decide.error)}</Alert> : null}
        {changes.isPending ? (
          <p role="status" className={`text-sm ${muted}`}>
            Loading…
          </p>
        ) : changes.isError ? (
          <Alert tone="error">{errorMessage(changes.error)}</Alert>
        ) : rows.length === 0 ? (
          <EmptyState
            title="No posted prices waiting"
            action={
              <Link to="/" className={secondaryLinkClass}>
                Back to Home
              </Link>
            }
          >
            Changed prices from the lookup helper appear here until you decide on them.
          </EmptyState>
        ) : null}
        {look.length > 0 ? (
          <section className="flex flex-col gap-3">
            <h2 className={sectionHeading}>Worth a look ({look.length})</h2>
            {list("Worth a look", look)}
          </section>
        ) : null}
        {ordinary.length > 0 ? (
          <section className="flex flex-col gap-3">
            <h2 className={sectionHeading}>Ordinary changes ({ordinary.length})</h2>
            {list("Ordinary changes", ordinary)}
          </section>
        ) : null}
        {label.length > 0 ? (
          <section className="flex flex-col gap-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className={sectionHeading}>Same price, sale changed ({label.length})</h2>
              {labelCount > 0 ? (
                <Button
                  variant="secondary"
                  disabled={decide.isPending}
                  onClick={() => run("record", labelReady, look.length)}
                >
                  Record {labelCount === 1 ? "this one" : `these ${labelCount}`}
                </Button>
              ) : null}
            </div>
            <p className={`text-sm ${muted}`}>
              The store page shows the price already recorded, now on sale or no longer on sale.
            </p>
            {list("Same price, sale changed", label)}
          </section>
        ) : null}
      </div>
    </>
  );
}

function Row({
  row,
  store,
  busy,
  onStore,
  onDecide,
}: {
  row: PriceChangeRow;
  store: string;
  busy: boolean;
  onStore: (id: string) => void;
  onDecide: (action: "record" | "reject") => void;
}) {
  const id = useId();
  const locations = useLocations({});
  const here = (locations.data ?? []).filter((l) => l.vendor.id === row.vendor_id);
  const name = nameOf(row);
  return (
    <div className="flex flex-col gap-2 text-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <Link to={`/catalog/products/${row.product_id}`} className={`font-medium ${rowLink}`}>
          {name}
        </Link>
        <span className={`tabular-nums ${muted}`}>
          {row.was_amount && row.was_qty && row.was_unit && row.was_at ? (
            <>
              last recorded {moneyForQty(row.was_amount, row.was_qty, row.was_unit)}
              {row.was_promo ? " on sale" : ""},{" "}
              <time dateTime={row.was_at}>{formatDateTime(row.was_at)}</time>
            </>
          ) : (
            "none recorded yet"
          )}
        </span>
      </div>
      {row.reasons.length > 0 ? (
        <p className="font-medium text-amber-800 dark:text-amber-300">
          {row.reasons.map((r) => REASONS[r]).join(". ")}.
        </p>
      ) : null}
      <ul aria-label={`Prices seen for ${name}`} className="flex flex-col gap-1">
        {row.changes.map((c) => (
          <li key={c.id} className="tabular-nums">
            {moneyForQty(c.amount, c.qty, c.unit)}{" "}
            {c.is_promo ? (
              <Badge tone="good">on sale</Badge>
            ) : row.was_promo ? (
              <Badge>not on sale</Badge>
            ) : null}{" "}
            <span className={muted}>
              seen <time dateTime={c.seen_at}>{formatDateTime(c.seen_at)}</time>
            </span>
          </li>
        ))}
      </ul>
      <p className={muted}>
        {row.vendor_name} ·{" "}
        <a
          href={row.canonical_url}
          target="_blank"
          rel="noopener noreferrer"
          className={`text-blue-700 dark:text-blue-300 ${rowLink}`}
        >
          store page
        </a>
      </p>
      <div className="flex flex-wrap items-end gap-2">
        <label htmlFor={id} className="flex flex-col gap-1">
          Record at
          <select
            id={id}
            aria-label={`Store to record ${name} at`}
            value={here.some((l) => l.id === store) ? store : ""}
            onChange={(e) => onStore(e.target.value)}
            className={`min-h-11 rounded-md border border-neutral-300 bg-white px-2 lg:min-h-9 dark:border-neutral-700 dark:bg-neutral-900 ${focusRing}`}
          >
            <option value="" disabled>
              {locations.isPending ? "Loading…" : "Choose a store"}
            </option>
            {here.map((l) => (
              <option key={l.id} value={l.id}>
                {l.name}
              </option>
            ))}
          </select>
        </label>
        {row.reasons.length > 0 ? (
          <Button
            variant="secondary"
            aria-label={`Record ${name}`}
            disabled={busy || !store}
            onClick={() => onDecide("record")}
          >
            Record
          </Button>
        ) : null}
        <Button
          variant="secondary"
          aria-label={`Reject ${name}`}
          disabled={busy}
          onClick={() => onDecide("reject")}
        >
          Reject
        </Button>
      </div>
    </div>
  );
}
