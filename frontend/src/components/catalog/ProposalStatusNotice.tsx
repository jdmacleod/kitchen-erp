import { Link } from "react-router";
import { useProduct } from "../../api/catalog";
import type { Proposal } from "../../api/proposals";
import { formatDate } from "../../lib/format";
import { Alert, focusRing } from "../ui";

const lineWord = (n: number) => (n === 1 ? "line" : "lines");

/** " Matched n lines reading X to Y." after accepting a page clipped for them (04, 2D). */
export function identifiedNote(
  proposal: Pick<Proposal, "result" | "for_lines">,
  product: string,
): string {
  const n = proposal.result?.match_undone ? 0 : (proposal.result?.identified_lines ?? 0);
  const reading = proposal.for_lines ? ` reading ${proposal.for_lines.raw_text_norm}` : "";
  if (n > 0) return ` Matched ${n} ${lineWord(n)}${reading} to ${product}.`;
  const left = proposal.for_lines?.waiting ?? 0;
  if (left === 0) return "";
  return ` ${left} ${lineWord(left)}${reading} still ${left === 1 ? "waits" : "wait"} in To identify.`;
}

/** Whether a proposal waits for lines that share no word with its page (issue 684). */
export function isAboutOther(proposal: Proposal): boolean {
  const lines = proposal.for_lines;
  return proposal.status === "pending" && lines?.shares_word === false && lines.waiting > 0;
}

/** Beside Accept: the page and the lines it was clipped for look like different things.
 * Accepting leaves the lines alone unless the person says to match them too. */
export function OtherLinesWarning({
  proposal,
  title,
  matchLines,
  onChange,
}: {
  proposal: Proposal;
  title: string;
  matchLines: boolean;
  onChange: (match: boolean) => void;
}) {
  const lines = proposal.for_lines;
  if (!lines || !isAboutOther(proposal)) return null;
  const which = lines.waiting === 1 ? "this line" : `these ${lines.waiting} lines`;
  return (
    <div
      role="group"
      aria-label="This page may be about something else"
      className="flex flex-col gap-1 rounded-md border border-amber-400 p-3 text-sm dark:border-amber-600"
    >
      <p className="text-amber-900 dark:text-amber-200">
        This page says {title || "something else"}. The{" "}
        {lines.waiting === 1 ? "line it was clipped for says" : "lines it was clipped for say"}{" "}
        <span className="font-mono">{lines.raw_text_norm}</span>.
      </p>
      <label className="inline-flex min-h-11 items-center gap-2">
        <input
          type="checkbox"
          checked={matchLines}
          onChange={(e) => onChange(e.target.checked)}
          className={`size-4 ${focusRing}`}
        />
        Match {which} at {lines.vendor_name} to it anyway
      </label>
    </div>
  );
}

/** A pending page clipped for waiting receipt lines says accepting identifies them. */
function ForLinesNotice({ proposal }: { proposal: Proposal }) {
  const lines = proposal.for_lines;
  if (!lines || lines.waiting === 0 || isAboutOther(proposal)) return null;
  return (
    <Alert tone="info" className="mb-4">
      Clipped for <span className="font-mono">{lines.raw_text_norm}</span> at {lines.vendor_name}:
      accepting also identifies its {lines.waiting} waiting {lines.waiting === 1 ? "line" : "lines"}
      .
    </Alert>
  );
}

/** What accepting it did, with the way to the product. */
function AcceptedNotice({ proposal, when }: { proposal: Proposal; when: string }) {
  const product = useProduct(proposal.product_id ?? undefined);
  const note = identifiedNote(proposal, product.data?.name ?? "the product");
  return (
    <Alert tone="info" className="mb-4">
      Accepted {when}
      {note ? `.${note}` : ""}
      {proposal.product_id ? (
        <>
          {" · "}
          <Link
            to={`/catalog/products/${proposal.product_id}`}
            className={`rounded-sm font-medium underline ${focusRing}`}
          >
            Open {product.data?.name ?? "the product"}
          </Link>
        </>
      ) : null}
    </Alert>
  );
}

/** Where a proposal stands: pending (and what accepting it also does), superseded, decided. */
export function StatusNotice({ proposal }: { proposal: Proposal }) {
  if (proposal.status === "pending") return <ForLinesNotice proposal={proposal} />;
  const when = proposal.decided_at ? formatDate(proposal.decided_at) : "";
  if (proposal.status === "superseded" && proposal.result?.closed === "nothing_new")
    return (
      <Alert tone="info" className="mb-4">
        Closed because it said nothing new about this product
      </Alert>
    );
  if (proposal.status === "superseded") {
    const newer = proposal.result?.superseded_by;
    return (
      <Alert tone="info" className="mb-4">
        A newer capture replaced this
        {newer ? (
          <>
            {" · "}
            <Link
              to={`/catalog/products/review/${newer}`}
              className={`rounded-sm font-medium underline ${focusRing}`}
            >
              Open it
            </Link>
          </>
        ) : null}
      </Alert>
    );
  }
  if (proposal.status === "accepted") return <AcceptedNotice proposal={proposal} when={when} />;
  return (
    <Alert tone="info" className="mb-4">
      Rejected {when}. The capture is kept.
    </Alert>
  );
}
