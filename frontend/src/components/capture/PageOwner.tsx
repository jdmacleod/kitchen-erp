import { useVendors } from "../../api/geo";
import { focusRing } from "../ui";

/** Whose page it is, when its address is no vendor's (04, 2M; issue 683). */
export type Owner =
  { kind: "vendor"; vendorId: string } | { kind: "maker"; name: string } | { kind: "none" };

export const NO_OWNER: Owner = { kind: "vendor", vendorId: "" };

/** Whether the person has said whose page it is. */
export function isAnswered(owner: Owner): boolean {
  if (owner.kind === "vendor") return owner.vendorId !== "";
  return owner.kind === "none" || owner.name.trim() !== "";
}

/** The answer as the capture carries it. */
export function ownerBody(owner: Owner): {
  vendor_id?: string;
  without_store?: boolean;
  maker?: string;
} {
  if (owner.kind === "vendor") return { vendor_id: owner.vendorId || undefined };
  return owner.kind === "none" ? { without_store: true } : { maker: owner.name.trim() };
}

const control =
  "min-h-11 rounded-md border border-neutral-300 bg-white px-2 dark:border-neutral-700 dark:bg-neutral-900";

/** Asks whose page it is: a vendor's, its maker's own, or neither. */
export function PageOwner({
  owner,
  onChange,
  remembered,
  suggestedMaker,
}: {
  owner: Owner;
  onChange: (owner: Owner) => void;
  /** The maker said for this site before; its page needs no answer. */
  remembered: string | null;
  suggestedMaker: string;
}) {
  const vendors = useVendors("", false, remembered === null);
  if (remembered !== null)
    return (
      <p className="text-sm">
        From {remembered}, its maker.{" "}
        <button
          type="button"
          onClick={() => onChange(NO_OWNER)}
          className={`inline-flex min-h-11 items-center rounded-sm text-blue-700 underline lg:min-h-9 dark:text-blue-300 ${focusRing}`}
        >
          Change
        </button>
      </p>
    );
  const isMaker = owner.kind === "maker";
  return (
    <div className="flex flex-col gap-2 rounded-md border border-amber-400 p-3 text-sm dark:border-amber-600">
      <p className="text-amber-900 dark:text-amber-200">Not one of your vendors.</p>
      <label className="flex flex-col gap-1">
        Which vendor is this?
        <select
          value={owner.kind === "vendor" ? owner.vendorId : ""}
          disabled={owner.kind !== "vendor"}
          onChange={(e) => onChange({ kind: "vendor", vendorId: e.target.value })}
          className={`${control} ${focusRing}`}
        >
          <option value="">Choose a vendor</option>
          {(vendors.data ?? []).map((v) => (
            <option key={v.id} value={v.id}>
              {v.name}
            </option>
          ))}
        </select>
      </label>
      <label className="inline-flex min-h-11 items-center gap-2">
        <input
          type="checkbox"
          checked={isMaker}
          onChange={(e) =>
            onChange(e.target.checked ? { kind: "maker", name: suggestedMaker } : NO_OWNER)
          }
          className={`size-4 ${focusRing}`}
        />
        The maker's own page (its price is for reference only)
      </label>
      {isMaker ? (
        <label className="flex flex-col gap-1">
          Who makes it?
          <input
            type="text"
            maxLength={120}
            autoComplete="off"
            value={owner.name}
            onChange={(e) => onChange({ kind: "maker", name: e.target.value })}
            className={`${control} ${focusRing}`}
          />
          <span className="text-xs text-neutral-600 dark:text-neutral-400">
            Remembered for this site.
          </span>
        </label>
      ) : null}
      <label className="inline-flex min-h-11 items-center gap-2">
        <input
          type="checkbox"
          checked={owner.kind === "none"}
          onChange={(e) => onChange(e.target.checked ? { kind: "none" } : NO_OWNER)}
          className={`size-4 ${focusRing}`}
        />
        Save without a store (no listing or price)
      </label>
    </div>
  );
}
