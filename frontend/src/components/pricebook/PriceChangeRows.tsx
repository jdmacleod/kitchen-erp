import { Link } from "react-router";
import type { ChangeSide, RepeatPurchase } from "../../api/priceChanges";
import { formatMoney, stripZeros } from "../../lib/decimal";
import { formatDate } from "../../lib/format";
import { changeWord, signedMoney } from "../../lib/priceChangeWords";
import { Badge } from "../catalog/fields";
import { focusRing, tapTarget } from "../ui";
import { formatUnitPrice } from "./PriceAge";

const muted = "text-neutral-600 dark:text-neutral-400";
const link = `${tapTarget} rounded-sm underline ${focusRing}`;

/** Repeat purchases, each with both prices, and what the change came to. */
export function PriceChangeRows({ label, items }: { label: string; items: RepeatPurchase[] }) {
  return (
    <ul
      aria-label={label}
      className="divide-y divide-neutral-200 rounded-lg border border-neutral-200 bg-white dark:divide-neutral-800 dark:border-neutral-800 dark:bg-neutral-900"
    >
      {items.map((item) => (
        <PriceChangeRow key={item.id} item={item} />
      ))}
    </ul>
  );
}

/**
 * More and less look the same but for the sign and the word: a rise is not an alarm,
 * and a sale that ended is not a price rise, so a sale price says so (20, 2Y-1).
 */
function PriceChangeRow({ item }: { item: RepeatPurchase }) {
  const counted = item.group === "more" || item.group === "same" || item.group === "less";
  return (
    <li className="flex flex-col px-3 py-3 text-sm lg:gap-0.5">
      <div className="flex items-center justify-between gap-3">
        <Link to={`/catalog/products/${item.product.id}`} className={`${link} font-semibold`}>
          {item.product.name}
        </Link>
        <p className="shrink-0 text-right">
          {counted && item.effect !== null ? (
            <span className="font-semibold tabular-nums">{signedMoney(item.effect)} </span>
          ) : null}
          {item.group === "check" ? (
            <Badge tone="warn">{changeWord(item)}</Badge>
          ) : (
            <span className={muted}>{changeWord(item)}</span>
          )}
        </p>
      </div>
      <Side label="Now" side={item.now} sale={item.sale_now} product={item.product.name} />
      <Side label="Last time" side={item.last} sale={item.sale_then} product={item.product.name} />
    </li>
  );
}

/** One purchase: its unit price, or what was paid when it has none, and a way to it. */
function Side({
  label,
  side,
  sale,
  product,
}: {
  label: string;
  side: ChangeSide;
  sale: boolean;
  product: string;
}) {
  const date = formatDate(side.purchased_at);
  const paid = formatMoney(side.paid);
  // One each at its unit price says nothing more: "$3.50 each" is the whole purchase.
  const one = side.unit === "each" && side.qty !== null && stripZeros(side.qty) === "1";
  const bought =
    side.qty === null || one ? paid : `${paid} for ${stripZeros(side.qty)} ${side.unit}`;
  return (
    <p className="flex flex-wrap items-center gap-x-2">
      <span className={muted}>{label}</span>
      <span className="tabular-nums">
        {side.unit_price === null ? bought : formatUnitPrice(side.unit_price, side.display_unit)}
      </span>
      {sale ? <Badge tone="good">on sale</Badge> : null}
      <Link
        to={`/shop/purchases/${side.purchase_id}`}
        aria-label={`${label}: ${product}, bought ${date} at ${side.store_name}`}
        className={link}
      >
        {date}
      </Link>
      <span className={muted}>
        {side.store_name}
        {side.unit_price === null || one ? "" : `, ${bought}`}
      </span>
    </p>
  );
}
