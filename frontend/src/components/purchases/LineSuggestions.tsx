import { formatPack } from "../../api/catalog";
import type { PurchaseLine, Suggestion } from "../../api/purchases";
import { suggestionText, type SupplyCategoryInfo } from "../../api/supplies";
import { Button, focusRing } from "../ui";

/** Why a suggestion is offered, in words; never the score, which decides only the order. */
function reason(s: Suggestion): string {
  switch (s.kind) {
    case "fuzzy":
      if (s.ignore) return "Like wording you ignored before";
      if (s.supply_category) return "Like wording you marked before";
      return "Like wording you matched before";
    case "alias_unconfirmed":
      return "The same wording, not confirmed yet";
    case "llm":
      return "Suggested by the model";
    case "similar":
      return "Similar name";
    case "code": {
      // "Rye loaf (code 20417, other wording)": the code, and the caution when there is one.
      const code = /\((code [^()]*)\)$/.exec(s.label)?.[1];
      return code ? `Same item ${code}` : "Same item code";
    }
  }
}

/** The product's pack, then why it is offered, then whose own brand it is (2R-2). */
function Details({ suggestion: s }: { suggestion: Suggestion }) {
  const p = s.product;
  const pack = p ? formatPack(p.pack_qty, p.pack_unit, p.pack_count, p.piece_name) : "";
  return (
    <span className="block text-xs font-normal text-neutral-600 dark:text-neutral-400">
      {[pack, reason(s), s.brand_note].filter(Boolean).join(" · ")}
    </span>
  );
}

/**
 * What an unidentified line may be (04, 2D; issue 590): the product's name first, then
 * its pack and a plain reason. `top` is the one a bare Enter accepts.
 */
export function LineSuggestions({
  line,
  top,
  categories,
  busy,
  touch,
  onAccept,
}: {
  line: PurchaseLine;
  top: Suggestion | null;
  categories: SupplyCategoryInfo[] | undefined;
  busy: boolean;
  touch?: boolean;
  onAccept: (s: Suggestion) => void;
}) {
  return (
    <ul aria-label={`Suggestions for line ${line.seq}`} className="mt-1 flex flex-col gap-2">
      {(line.suggestions ?? []).map((s, i) => {
        const key = `${s.kind}-${s.product_id ?? "ignore"}-${i}`;
        const label = `Accept ${suggestionText(s, categories, "ignoring this line")}`;
        return touch ? (
          <li key={key}>
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                onAccept(s);
              }}
              aria-label={label}
              className={`flex min-h-11 w-full items-center rounded-lg border px-3 py-1.5 text-left text-sm disabled:opacity-50 ${focusRing} ${
                s === top
                  ? "border-neutral-400 bg-neutral-100 font-medium dark:border-neutral-600 dark:bg-neutral-800"
                  : "border-neutral-300 dark:border-neutral-700"
              }`}
            >
              <span className="min-w-0">
                {suggestionText(s, categories)}
                <Details suggestion={s} />
              </span>
            </button>
          </li>
        ) : (
          <li key={key} className="flex flex-col items-start gap-1 text-xs">
            <span className={s === top ? "font-medium" : ""}>
              {suggestionText(s, categories)}
              <Details suggestion={s} />
            </span>
            <Button
              variant="secondary"
              className="min-h-11 px-2 text-xs lg:min-h-7"
              disabled={busy}
              onClick={() => {
                onAccept(s);
              }}
            >
              {s === top ? "Accept (Enter)" : "Accept"}
            </Button>
          </li>
        );
      })}
    </ul>
  );
}
