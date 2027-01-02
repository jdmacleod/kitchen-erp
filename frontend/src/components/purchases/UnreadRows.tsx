import { useState } from "react";
import type { LineAddInput, Purchase, PurchaseLine } from "../../api/purchases";
import { formatMoney } from "../../lib/decimal";
import {
  rowChoices,
  rowReading,
  unreadRows,
  type RowChoice,
  type UnreadRow,
} from "../../lib/unreadRows";
import { Alert, Button } from "../ui";

/** Said first, so a finished receipt reads as finished (issue 676). */
export function ReadyToCommit({ purchase }: { purchase: Purchase }) {
  return (
    <Alert tone="success">
      The lines match the receipt's total of {formatMoney(purchase.total)}, and every item has a
      product. Ready to commit.
    </Alert>
  );
}

interface UnreadRowsProps {
  purchase: Purchase;
  lines: PurchaseLine[];
  busy: boolean;
  onAdd: (input: LineAddInput) => void;
  onSettle: (row: string, notNeeded: boolean) => void;
}

const ADD: Record<RowChoice["kind"], string> = {
  purchase: "Add as a purchase",
  saving: "Add as a saving",
  saving_in_price: "Add as a saving in the price",
};

const rowButton = "min-h-11 px-2 text-xs lg:min-h-8";

/**
 * Rows the scan prints like purchases that no line accounts for (issue 181). Each
 * says what the receipt's figures make of it, and what a purchase or a saving would
 * do to the lines' total, before a person picks one or says it isn't needed (676).
 */
export function UnreadRows({ purchase, lines, busy, onAdd, onSettle }: UnreadRowsProps) {
  const rows = unreadRows(purchase, lines);
  if (rows.length === 0) {
    return (
      <Alert tone="info">
        Some rows on the receipt print an amount but were not read as lines. Compare the lines with
        the receipt image and add any that are missing.
      </Alert>
    );
  }
  const undecided = rows.some((r) => r.state === "open" && !rowReading(purchase, rows, r));
  return (
    <Alert tone="info">
      {rows.length === 1
        ? "This row on the receipt prints an amount but was not read as a line:"
        : "These rows on the receipt print an amount but were not read as lines:"}
      <ul className="my-1 flex flex-col gap-2 pl-1">
        {rows.map((row, i) => (
          <RowItem
            key={i}
            row={row}
            reading={rowReading(purchase, rows, row)}
            choices={rowChoices(purchase, row)}
            busy={busy}
            onAdd={onAdd}
            onSettle={onSettle}
          />
        ))}
      </ul>
      {undecided ? "Check each against the receipt image before you choose." : null}
    </Alert>
  );
}

interface RowItemProps {
  row: UnreadRow;
  reading: string | null;
  choices: RowChoice[];
  busy: boolean;
  onAdd: (input: LineAddInput) => void;
  onSettle: (row: string, notNeeded: boolean) => void;
}

function RowItem({ row, reading, choices, busy, onAdd, onSettle }: RowItemProps) {
  const [anyway, setAnyway] = useState(false);
  const text = <span className="font-mono text-xs">{row.row}</span>;
  if (row.state !== "open") {
    return (
      <li className="flex flex-wrap items-center gap-2">
        {text}
        <span className="text-xs">{row.state === "added" ? "Added" : "Not needed"}</span>
        {row.state === "not_needed" ? (
          <Button
            variant="ghost"
            className={rowButton}
            disabled={busy}
            onClick={() => onSettle(row.row, false)}
          >
            Undo
          </Button>
        ) : null}
      </li>
    );
  }
  const nothingToAdd = reading?.endsWith("Nothing to add.") ?? false;
  const choosing = !nothingToAdd || anyway;
  return (
    <li className="flex flex-col gap-1">
      <span className="flex flex-wrap items-center gap-2">
        {text}
        {choosing ? null : (
          <Button variant="ghost" className={rowButton} onClick={() => setAnyway(true)}>
            Add it anyway
          </Button>
        )}
      </span>
      {reading ? <span>{reading}</span> : null}
      {choosing ? (
        <>
          <span className="flex flex-wrap items-center gap-2">
            {choices.map((choice) => (
              <Button
                key={choice.kind}
                variant="secondary"
                className={rowButton}
                disabled={busy}
                onClick={() => onAdd(choice.input)}
              >
                {ADD[choice.kind]} {formatMoney(row.amount)}
              </Button>
            ))}
            <Button
              variant="secondary"
              className={rowButton}
              disabled={busy}
              onClick={() => onSettle(row.row, true)}
            >
              Not needed
            </Button>
          </span>
          {choices.map((choice) => (
            <span key={choice.kind} className="text-xs">
              {choice.effect}
            </span>
          ))}
        </>
      ) : null}
    </li>
  );
}
