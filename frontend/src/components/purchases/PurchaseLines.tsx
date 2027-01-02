import type { ReactNode } from "react";
import { Link } from "react-router";
import { formatPack, productTitle, trimDecimal } from "../../api/catalog";
import {
  resolutionLabel,
  type Purchase,
  type PurchaseLine,
  type Resolution,
} from "../../api/purchases";
import { isSetAside } from "../../api/supplies";
import { formatMoney } from "../../lib/decimal";
import { Badge } from "../catalog/fields";
import { CategoryChip } from "../CategoryChip";
import { focusRing, tapTarget } from "../ui";
import { BestBy } from "./BestBy";
import { SupplyName } from "./KitchenSupply";

const muted = "text-neutral-600 dark:text-neutral-400";
// A table cell from lg; below it, a place in its line's card.
const cell = "lg:table-cell lg:py-2 lg:pr-3 lg:align-middle";

/**
 * A committed or removed purchase's lines: a table from lg, and below it a card for
 * each line, so nothing is reached only by scrolling sideways (issue 713).
 */
export function PurchaseLines({
  purchase: p,
  voided = false,
}: {
  purchase: Purchase;
  voided?: boolean;
}) {
  return (
    <div className="lg:overflow-x-auto">
      <div role="table" aria-label="Lines" className="w-full text-sm lg:table lg:border-collapse">
        <div role="rowgroup" className="hidden lg:table-header-group">
          <div role="row" className={`text-left text-xs font-semibold lg:table-row ${muted}`}>
            <Head>#</Head>
            <Head>Product</Head>
            <Head right>Qty</Head>
            <Head right>Unit price</Head>
            <Head right>Total</Head>
            <Head>Best by</Head>
            <Head>Flags</Head>
            <Head>Observation</Head>
          </div>
        </div>
        <div
          role="rowgroup"
          className="divide-y divide-neutral-200 lg:table-row-group dark:divide-neutral-800"
        >
          {p.lines.map((l) => (
            <LineRow key={l.id} purchaseId={p.id} line={l} voided={voided} />
          ))}
        </div>
      </div>
    </div>
  );
}

function Head({ right = false, children }: { right?: boolean; children: ReactNode }) {
  return (
    <div
      role="columnheader"
      className={`border-b border-neutral-200 py-2 pr-3 lg:table-cell dark:border-neutral-800 ${right ? "text-right" : ""}`}
    >
      {children}
    </div>
  );
}

function LineRow({
  purchaseId,
  line,
  voided,
}: {
  purchaseId: string;
  line: PurchaseLine;
  voided: boolean;
}) {
  const isItem = line.line_kind === "item";
  const flags = line.flags.filter((f) => f !== "left_waiting");
  return (
    <div
      role="row"
      className={`grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-3 gap-y-1 py-3 lg:table-row ${isItem ? "" : muted}`}
    >
      <div role="cell" className={`${cell} tabular-nums max-lg:hidden`}>
        {line.seq}
      </div>
      <div role="cell" className={`${cell} min-w-0 max-lg:col-start-1 max-lg:row-start-1`}>
        <LineName line={line} />
      </div>
      <div
        role="cell"
        className={`${cell} tabular-nums max-lg:col-start-1 max-lg:row-start-2 lg:text-right lg:whitespace-nowrap`}
      >
        {line.qty !== null ? `${trimDecimal(line.qty)} × ${line.unit ?? ""}` : "—"}
      </div>
      <UnitPrice price={line.unit_price} />
      <div
        role="cell"
        className={`${cell} text-right tabular-nums max-lg:col-start-2 max-lg:row-start-1 max-lg:font-semibold`}
      >
        {line.line_total !== null ? formatMoney(line.line_total) : "—"}
      </div>
      <div
        role="cell"
        className={`${cell} max-lg:col-start-1 max-lg:row-start-3 max-lg:empty:hidden lg:align-top`}
      >
        {isItem && line.product ? (
          <>
            <span className={`text-xs lg:hidden ${muted}`}>Best by</span>
            <BestBy purchaseId={purchaseId} line={line} editable={!voided} />
          </>
        ) : null}
      </div>
      <div
        role="cell"
        className={`${cell} max-lg:col-span-2 max-lg:row-start-4 max-lg:empty:hidden`}
      >
        {flags.length > 0 ? (
          <span className="flex flex-wrap gap-1">
            {flags.map((f) => (
              <Badge key={f} tone="warn">
                {f.replaceAll("_", " ")}
              </Badge>
            ))}
          </span>
        ) : null}
      </div>
      <div
        role="cell"
        className={`${cell} max-lg:col-start-2 max-lg:row-start-3 max-lg:text-right max-lg:empty:hidden`}
      >
        <PriceRecord line={line} voided={voided} />
      </div>
    </div>
  );
}

/** On a card it says what it is ("$1.50 each") and is left out when there is none. */
function UnitPrice({ price }: { price: string | null }) {
  return (
    <div
      role="cell"
      className={`${cell} text-right tabular-nums max-lg:col-start-2 max-lg:row-start-2 ${price === null ? "max-lg:hidden" : ""}`}
    >
      {price !== null ? formatMoney(price, 2, 4) : "—"}
      {price !== null ? <span className="lg:hidden"> each</span> : null}
    </div>
  );
}

/** The product the line was matched to, or its receipt text and why it has none. */
function LineName({ line }: { line: PurchaseLine }) {
  const resolution = line.resolution as Resolution | null;
  if (!line.product) {
    return (
      <span>
        {line.raw_text ?? "—"} <NoProduct line={line} />
      </span>
    );
  }
  const pack = formatPack(line.product.pack_qty, line.product.pack_unit);
  return (
    <>
      <Link
        to={`/catalog/products/${line.product.id}`}
        className={`${tapTarget} rounded-sm font-medium underline-offset-2 hover:underline ${focusRing}`}
      >
        {productTitle(line.product)}
      </Link>
      {pack ? <span className={muted}> · {pack}</span> : null}{" "}
      <CategoryChip category={line.product.category} categoryKey={line.product.category_key} />
      {resolution && resolution !== "manual" ? (
        <span className={`ml-1 text-xs ${muted}`}>{resolutionLabel[resolution]}</span>
      ) : null}
    </>
  );
}

function NoProduct({ line }: { line: PurchaseLine }) {
  if (line.line_kind !== "item") return <Badge>{line.line_kind}</Badge>;
  if (line.resolution === "supply")
    return (
      <>
        <Badge>kitchen supply</Badge> <SupplyName category={line.supply_category} />
      </>
    );
  if (line.resolution === "ignored") return <Badge>ignored</Badge>;
  return <Badge tone="warn">unresolved</Badge>;
}

/** Whether the line's price reached the price book, or was taken back with the purchase. */
function PriceRecord({ line, voided }: { line: PurchaseLine; voided: boolean }) {
  if (voided) return line.recorded ? <Badge>voided</Badge> : null;
  if (line.line_kind !== "item" || isSetAside(line)) return null;
  return line.observation_id ? (
    <Badge tone="good">observed</Badge>
  ) : (
    <Badge tone="warn">no observation</Badge>
  );
}
