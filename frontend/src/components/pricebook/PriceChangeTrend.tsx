import type { ChangeQuarter, PriceChangeTrend } from "../../api/priceChanges";
import { groupLabel } from "../../lib/priceChangeWords";
import { Disclosure } from "../catalog/fields";

const muted = "text-neutral-600 dark:text-neutral-400";
const PARTS = ["more", "same", "less"] as const;
type Part = (typeof PARTS)[number];

/**
 * One neutral, three steps: no rise or fall is coloured (UI-10.2). The parts also keep
 * one order, top to bottom, and an outline where the fill is close to the card.
 */
const FILL: Record<Part, string> = {
  more: "border-neutral-700 bg-neutral-700 text-white dark:border-neutral-200 dark:bg-neutral-200 dark:text-neutral-950",
  same: "border-neutral-500 bg-neutral-200 text-neutral-900 dark:bg-neutral-800 dark:text-neutral-100",
  less: "border-neutral-500 bg-neutral-400 text-neutral-950 dark:bg-neutral-600 dark:text-neutral-50",
};

/** Below this share a label would not fit inside its part; the table has every number. */
const LABEL_FROM = 12;

const MONTHS = ["January to March", "April to June", "July to September", "October to December"];

export const countOf = (q: ChangeQuarter) => q.more + q.same + q.less;

function quarterOf(q: ChangeQuarter): { year: string; n: number } {
  const [year, month] = q.from.split("-");
  return { year, n: (Number(month) + 2) / 3 };
}

const percentOf = (q: ChangeQuarter, part: Part) => Math.round((q[part] / countOf(q)) * 100);

/** The share that cost more, about the same and less in each quarter (20, 2Y-3). */
export function TrendChart({ trend }: { trend: PriceChangeTrend }) {
  const { quarters, min_for_bar } = trend;
  const thin = quarters.some((q) => countOf(q) < min_for_bar);
  return (
    <figure>
      <ul className="mb-3 flex flex-wrap gap-x-4 gap-y-1 text-xs" aria-hidden="true">
        {PARTS.map((part) => (
          <li key={part} className="inline-flex items-center gap-1.5">
            <span className={`size-3 rounded-sm border ${FILL[part]}`} />
            {groupLabel[part]}
          </li>
        ))}
      </ul>
      <div
        role="img"
        aria-label="Share of repeat purchases that cost more, about the same and less, by quarter. The table below has the numbers."
        className="grid grid-cols-8 gap-1 text-center text-[11px] tabular-nums sm:gap-3 sm:text-xs"
      >
        {quarters.map((q, i) => (
          <Quarter
            key={q.from}
            quarter={q}
            bar={countOf(q) >= min_for_bar}
            current={i === quarters.length - 1}
          />
        ))}
      </div>
      <figcaption className={`mt-2 text-xs ${muted}`}>
        The number under each quarter is how many repeat purchases it had.
        {thin ? ` A quarter with fewer than ${min_for_bar} has no bar.` : ""}
      </figcaption>
      <Disclosure summary="Show the numbers" className="mt-1">
        <TrendTable quarters={quarters} />
      </Disclosure>
    </figure>
  );
}

function Quarter({
  quarter,
  bar,
  current,
}: {
  quarter: ChangeQuarter;
  bar: boolean;
  current: boolean;
}) {
  const { year, n } = quarterOf(quarter);
  return (
    <div data-testid="quarter" className="flex min-w-0 flex-col">
      <div className="mx-auto flex h-40 w-full max-w-12 flex-col gap-0.5 border-b border-neutral-300 dark:border-neutral-700">
        {bar
          ? PARTS.filter((part) => quarter[part] > 0).map((part) => {
              const percent = percentOf(quarter, part);
              return (
                <div
                  key={part}
                  data-part={part}
                  title={`${groupLabel[part]}: ${quarter[part]} of ${countOf(quarter)} (${percent}%)`}
                  style={{ flexGrow: quarter[part], flexBasis: 0 }}
                  className={`flex min-h-0.5 items-center justify-center overflow-hidden rounded-sm border ${FILL[part]}`}
                >
                  {percent >= LABEL_FROM ? `${percent}%` : null}
                </div>
              );
            })
          : null}
      </div>
      <span className="mt-1 font-semibold">{countOf(quarter)}</span>
      <span>Q{n}</span>
      <span className={muted}>{year}</span>
      {current ? <span className={muted}>so far</span> : null}
    </div>
  );
}

function TrendTable({ quarters }: { quarters: ChangeQuarter[] }) {
  const cell = "py-1.5 pl-3 text-right tabular-nums";
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <caption className="sr-only">Repeat purchases by quarter</caption>
        <thead>
          <tr className="border-b border-neutral-300 dark:border-neutral-700">
            <th scope="col" className="py-1.5 text-left font-medium">
              Quarter
            </th>
            {PARTS.map((part) => (
              <th key={part} scope="col" className="py-1.5 pl-3 text-right font-medium">
                {groupLabel[part]}
              </th>
            ))}
            <th scope="col" className="py-1.5 pl-3 text-right font-medium">
              All
            </th>
          </tr>
        </thead>
        <tbody>
          {quarters.map((q, i) => (
            <tr key={q.from} className="border-b border-neutral-200 dark:border-neutral-800">
              <th scope="row" className="py-1.5 text-left font-normal">
                {MONTHS[quarterOf(q).n - 1]} {quarterOf(q).year}
                {i === quarters.length - 1 ? ", so far" : ""}
              </th>
              {PARTS.map((part) => (
                <td key={part} className={cell}>
                  {q[part]}
                </td>
              ))}
              <td className={cell}>{countOf(q)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
