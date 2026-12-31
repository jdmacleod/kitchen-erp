import type { NeedsBridgeItem } from "../../api/pricebook";
import { Card } from "../../components/ui";
import { NeedsBridgeRow } from "./NeedsBridgeRow";

/** "71 products · 64 need a pack size · 3 need a density" */
function summary(shown: NeedsBridgeItem[]): string {
  const products = new Set(shown.map((i) => i.product.id)).size;
  const need = (status: NeedsBridgeItem["status"], what: string) => {
    const n = shown.filter((i) => i.status === status).length;
    return n > 0 ? ` · ${n} ${n === 1 ? "needs" : "need"} ${what}` : "";
  };
  return `${products === 1 ? "1 product" : `${products} products`}${need("no_pack", "a pack size")}${need("no_density", "a density")}`;
}

/** One group of Needs a bridge. The open editor and panel are the page's: one at a
 * time across both groups. */
export function BridgeTable({
  label,
  items: shown,
  counted,
  editing,
  setEditing,
  panel,
  setPanel,
  onSaved,
}: {
  label: string;
  items: NeedsBridgeItem[];
  /** Whether a unit counts pieces. */
  counted: (unit: string | null) => boolean;
  editing: string | null;
  setEditing: (productId: string | null) => void;
  panel: string | null;
  setPanel: (panel: string | null) => void;
  onSaved: (productId: string, title: string) => void;
}) {
  return (
    <Card>
      <p role="status" className="mb-3 text-sm text-neutral-600 dark:text-neutral-400">
        {summary(shown)}
      </p>
      <div className="overflow-x-auto">
        <table className="w-full text-sm" aria-label={label}>
          <thead>
            <tr className="border-b border-neutral-200 text-left text-xs font-semibold text-neutral-600 dark:text-neutral-400 dark:border-neutral-800">
              <th className="py-2 pr-3">Ingredient</th>
              <th className="py-2 pr-3">Product</th>
              <th className="py-2 pr-3">Missing</th>
              <th className="py-2 pr-3 text-right">Prices waiting</th>
              <th className="py-2 pr-3">Latest</th>
              <th className="py-2">Fix</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-neutral-200 dark:divide-neutral-800">
            {shown.map((item) => {
              const rowKey = `${item.product.id}-${item.status}`;
              const open = item.status === "no_pack" && editing === item.product.id;
              const toMl = item.switch_to_ml === true && panel === `ml:${rowKey}`;
              const weighing = panel === `weigh:${rowKey}`;
              return (
                <NeedsBridgeRow
                  key={rowKey}
                  item={item}
                  counted={counted}
                  open={open}
                  onTogglePack={() => setEditing(open ? null : item.product.id)}
                  onPackSaved={(title) => onSaved(item.product.id, title)}
                  toMl={toMl}
                  onToggleMl={() => setPanel(toMl ? null : `ml:${rowKey}`)}
                  weighing={weighing}
                  onToggleWeigh={() => setPanel(weighing ? null : `weigh:${rowKey}`)}
                  onPanelDone={() => setPanel(null)}
                />
              );
            })}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
