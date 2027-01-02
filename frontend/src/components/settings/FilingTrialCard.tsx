import { Link } from "react-router";
import { errorMessage } from "../../api/client";
import { useFilingTrial, type FilingCondition, type FilingTrial } from "../../api/filingTrial";
import { formatDate } from "../../lib/format";
import { Alert, Card, focusRing, sectionHeading, tapTarget } from "../ui";

const muted = "text-sm text-neutral-600 dark:text-neutral-400";

const missedText: Record<FilingCondition, string> = {
  store: "store not certain",
  date: "date not certain",
  total: "total not read, or the lines don't add up to it",
  flags: "something flagged",
  twin: "may be a receipt already read",
};

const receipts = (n: number) => `${n} ${n === 1 ? "receipt" : "receipts"}`;

function Counts({ trial }: { trial: FilingTrial }) {
  if (trial.checked === 0)
    return <p className={muted}>No receipts checked yet. New ones are checked as they are read.</p>;
  const missed = Object.entries(trial.missed) as [FilingCondition, number][];
  return (
    <div className={`flex flex-col gap-2 ${muted}`}>
      <p>
        {receipts(trial.checked)} checked, {trial.met} met the bar
        {trial.waiting > 0 ? `, ${trial.waiting} of those not committed yet` : ""}.
      </p>
      {missed.length > 0 ? (
        <div>
          <p>Why the others missed it (one can miss for several reasons):</p>
          <ul className="list-disc pl-5">
            {missed.map(([condition, n]) => (
              <li key={condition}>
                {missedText[condition]}: {n}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {trial.phone_only > 0 ? (
        <p>
          {receipts(trial.phone_only)} missed it only because a phone number, not a store number,
          placed the store.
        </p>
      ) : null}
      {trial.amounts_changed > 0 ? (
        <p>
          Item amounts were changed on {receipts(trial.amounts_changed)}. That doesn't restart the
          count.
        </p>
      ) : null}
    </div>
  );
}

function WrongOnes({ wrong }: { wrong: FilingTrial["wrong"] }) {
  if (wrong.length === 0) return null;
  return (
    <div>
      <h3 className="text-sm font-medium">Would have been filed wrongly</h3>
      <ul className="text-sm">
        {wrong.map((w) => (
          <li key={w.purchase_id} className="flex flex-wrap items-center gap-x-3">
            <Link
              to={`/shop/purchases/${w.purchase_id}`}
              className={`${tapTarget} rounded-sm font-medium underline ${focusRing}`}
            >
              Committed {formatDate(w.decided_at)}
            </Link>
            <span className="text-neutral-600 dark:text-neutral-400">
              you changed the {w.differed.join(" and the ")}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Settings → System: how the trial of receipts that file themselves is going (22, 2Z). */
export function FilingTrialCard() {
  const query = useFilingTrial();
  const trial = query.data;
  return (
    <Card>
      <h2 className={`${sectionHeading} mb-1`}>Receipts that file themselves</h2>
      <p className={`mb-3 ${muted}`}>
        A trial. Each receipt is checked against a strict bar as it is read, then compared with what
        you commit. Nothing is filed for you.
      </p>
      {query.isPending ? (
        <p role="status" className={muted}>
          Counting…
        </p>
      ) : query.isError ? (
        <Alert tone="error">{errorMessage(query.error)}</Alert>
      ) : trial ? (
        <div className="flex flex-col gap-3">
          <p className="font-medium">
            Trial: {Math.min(trial.in_a_row, trial.target)} of {trial.target} in a row
          </p>
          {trial.in_a_row >= trial.target ? (
            <p className={muted}>
              The trial has passed. Filing receipts for you isn't available yet, so you still commit
              each one.
            </p>
          ) : null}
          <Counts trial={trial} />
          <WrongOnes wrong={trial.wrong} />
        </div>
      ) : null}
    </Card>
  );
}
