import { useId, useState } from "react";
import { errorMessage } from "../../api/client";
import { useChooseSize, type PageSize, type Proposal } from "../../api/proposals";
import { showPrice, showValue } from "../../pages/catalog/reviewValues";
import { Alert, Button, Field, focusRing } from "../ui";

const OTHER = "other";

/** What a size says beside its name: its pack unless the name has it, and its price. */
function details(size: PageSize): string {
  const pack = size.pack ? showValue("pack", size.pack) : "";
  const known = size.name.toLowerCase().replace(/\s/g, "").includes(pack.replace(/\s/g, ""));
  return [
    pack && !known ? (size.bundle ? `${pack} each` : pack) : "",
    size.price ? showPrice(size.price) : "",
    size.on_page ? "The one on the page" : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

/** The number the person took before, when this bundle is the one chosen. */
function heldBefore(proposal: Proposal, size: PageSize): number | null {
  if (proposal.chosen_size !== size.key) return null;
  const pieces = proposal.fields.pieces?.value as { count?: string } | undefined;
  if (pieces?.count) return Number(pieces.count);
  // Without pieces, the whole pack is how many there are of what each one holds.
  const held = proposal.fields.pack?.value as { qty?: string } | undefined;
  const count = Math.round(Number(held?.qty) / Number(size.pack?.qty ?? 1));
  return count > 0 ? count : null;
}

/** What Accept waits for: a size, when the page lists several. */
export function sizeBlocker(proposal: Proposal, open: boolean): string | null {
  if (proposal.status !== "pending") return null;
  const unanswered = Boolean(proposal.sizes?.length) && !proposal.chosen_size;
  return open || unanswered ? "Choose which size you buy" : null;
}

function BundleCount({
  offered,
  onTake,
}: {
  offered: number | null;
  onTake: (count: number) => void;
}) {
  const id = useId();
  const [count, setCount] = useState(offered === null ? "" : String(offered));
  const valid = /^[1-9]\d{0,2}$/.test(count.trim());
  return (
    <div className="flex flex-wrap items-end gap-2 px-3">
      <Field
        id={id}
        label="How many are in it?"
        inputMode="numeric"
        className="w-40"
        value={count}
        onChange={(e) => setCount(e.target.value)}
        onKeyDown={(e) => {
          if (e.key !== "Enter" || e.metaKey || e.ctrlKey || !valid) return;
          e.preventDefault();
          onTake(Number(count));
        }}
      />
      <Button variant="secondary" disabled={!valid} onClick={() => onTake(Number(count))}>
        Use this bundle
      </Button>
    </div>
  );
}

/** "Which size do you buy?", for a maker's page that lists several or sells a bundle (04, 2M;
 * issue 683). Nothing for any other page. Only the chosen size's details are then shown. */
export function SizePicker({
  proposal,
  readOnly,
  onOpen,
  headingClass,
}: {
  proposal: Proposal;
  readOnly: boolean;
  /** A size is picked but not yet taken, so the details shown are not its own. */
  onOpen: (open: boolean) => void;
  headingClass: string;
}) {
  const id = useId();
  const choose = useChooseSize(proposal.id);
  const sizes = proposal.sizes ?? [];
  const chosen = proposal.chosen_size ?? null;
  const [picked, setPicked] = useState<string | null>(chosen);
  if (sizes.length === 0) return null;
  const current = sizes.find((s) => s.key === picked);
  // A choice that didn't take leaves the one before it.
  const take = (input: { size: string; count?: number }) => {
    onOpen(true); // nothing is accepted against the size before it
    choose.mutate(input, {
      onSuccess: () => onOpen(false),
      onError: () => {
        onOpen(false);
        setPicked(chosen);
      },
    });
  };
  const pick = (key: string, bundle: boolean) => {
    setPicked(key);
    if (bundle) onOpen(key !== chosen);
    else take({ size: key });
  };
  const rows = [
    ...sizes.map((s) => ({ key: s.key, name: s.name, note: details(s), bundle: s.bundle })),
    { key: OTHER, name: "None of these", note: "You fill in the size", bundle: false },
  ];
  return (
    <fieldset disabled={readOnly || choose.isPending} className="flex flex-col gap-2">
      <legend className={headingClass}>Which size do you buy?</legend>
      <div className="flex flex-col gap-1">
        {rows.map((row) => (
          <label
            key={row.key}
            className="flex min-h-11 cursor-pointer items-center gap-3 rounded-md px-3 py-1 text-sm has-checked:bg-neutral-100 lg:min-h-9 dark:has-checked:bg-neutral-800"
          >
            <input
              type="radio"
              name={`${id}-size`}
              checked={picked === row.key}
              onChange={() => pick(row.key, row.bundle)}
              className={`size-4 shrink-0 ${focusRing}`}
            />
            <span className="flex min-w-0 flex-col">
              <span>{row.name}</span>{" "}
              {row.note ? (
                <span className="text-xs text-neutral-600 dark:text-neutral-400">{row.note}</span>
              ) : null}
            </span>
          </label>
        ))}
      </div>
      {current?.bundle ? (
        <BundleCount
          key={current.key}
          offered={heldBefore(proposal, current) ?? current.count}
          onTake={(count) => take({ size: current.key, count })}
        />
      ) : null}
      {choose.isError ? <Alert tone="error">{errorMessage(choose.error)}</Alert> : null}
    </fieldset>
  );
}
