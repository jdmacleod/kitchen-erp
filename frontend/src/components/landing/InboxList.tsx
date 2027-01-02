import { useId, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { errorMessage } from "../../api/client";
import type { InboxItem, InboxKind } from "../../api/inbox";
import { needsYou, readingSentence, readingTotal, useInbox } from "../../api/inbox";
import { formatSince } from "../../lib/format";
import { ingestErrorText } from "../../lib/ingestErrors";
import { Badge, type BadgeTone } from "../catalog/fields";
import { useChrome } from "../chrome";
import { TrustBadge } from "../purchases/TrustBadge";
import { Alert, Button, Card, focusRing, secondaryLinkClass, tapTarget } from "../ui";

const kinds: Record<InboxKind, { label: string; tone: BadgeTone }> = {
  receipt: { label: "Receipt", tone: "neutral" },
  // Squash, not tomato: nothing failed, but its lines are far off its total (issue 121).
  receipt_held: { label: "Careful look", tone: "warn" },
  // The one kind in tomato: a read that failed is the only row about an error (G5).
  receipt_failed: { label: "Couldn't read", tone: "danger" },
  identify: { label: "Identify", tone: "neutral" },
  bridge: { label: "Bridge", tone: "neutral" },
  vendor_suggestions: { label: "Vendors", tone: "neutral" },
  link: { label: "Link", tone: "neutral" },
  usda: { label: "USDA", tone: "neutral" },
  // Densities and measures nobody has checked against a label (issue 356).
  unconfirmed_bridges: { label: "Bridge", tone: "neutral" },
  new_product: { label: "Products", tone: "neutral" },
  product_update: { label: "Products", tone: "neutral" },
  // Receipts whose re-read would change their lines (04, 2S).
  reread: { label: "Re-read", tone: "neutral" },
  // Drafts read with older line rules, to re-check together (issue 382).
  older_rules: { label: "Re-read", tone: "neutral" },
  duplicates: { label: "Products", tone: "neutral" },
  ingredient_duplicates: { label: "Ingredients", tone: "neutral" },
  catalog_cleanup: { label: "Catalog", tone: "neutral" },
  posted_prices: { label: "Prices", tone: "neutral" },
  // Recipe names that resolve to no ingredient (07, 3C; UI-7.2): one row, like Identify.
  recipe: { label: "Recipe", tone: "neutral" },
  // Watched ingredients' flyer offers to match (18, F13), and a store's circular
  // whose week went unread: it never blocks anything, so not in tomato (U8).
  flyer_offers: { label: "Offers", tone: "neutral" },
  flyer_sources: { label: "Circular", tone: "warn" },
  // The backup drive is away, the disk is full, or a nightly run failed (Part 1,
  // d7). Squash, like an unread circular: a person should look, and nothing else
  // in the system is blocked while they have not.
  backups: { label: "Backups", tone: "warn" },
};

/** Rows shown on a phone before "See all" (G6). */
const PHONE_ROWS = 3;

function Row({ item, phoneHidden }: { item: InboxItem; phoneHidden: boolean }) {
  const kind = kinds[item.kind] ?? { label: item.kind, tone: "neutral" as const };
  const error = item.error_code ? ingestErrorText(item.error_code).message : null;
  const titleId = useId();
  return (
    <li
      data-testid="inbox-item"
      className={`grid grid-cols-[auto_1fr] items-center gap-x-3 gap-y-2 border-t border-neutral-200 py-3 first:border-t-0 sm:col-span-3 sm:grid-cols-subgrid dark:border-neutral-800 ${
        phoneHidden ? "max-lg:hidden" : ""
      }`}
    >
      <span>
        <Badge tone={kind.tone}>{kind.label}</Badge>
      </span>
      <span className="min-w-0">
        <span className="flex flex-wrap items-center gap-x-2 font-medium">
          <span id={titleId}>{item.title}</span>
          {/* A receipt's reading, before it is opened (issue 122). */}
          {item.kind === "receipt" ? <TrustBadge trust={item.trust} gap={item.gap} /> : null}
        </span>
        <span className="block text-sm text-neutral-600 dark:text-neutral-400">
          {error ? `${error} ` : null}
          {item.detail}
        </span>
      </span>
      <Link
        to={item.action_route}
        aria-describedby={titleId}
        className={`${secondaryLinkClass} col-span-2 sm:col-span-1`}
      >
        {item.action_label}
      </Link>
    </li>
  );
}

/** This week's questions as one row, whatever number is left (22, UI-11). */
function QuestionsRow({ left }: { left: number }) {
  const titleId = useId();
  return (
    <li
      data-testid="questions-row"
      className="grid grid-cols-[auto_1fr] items-center gap-x-3 gap-y-2 border-t border-neutral-200 py-3 first:border-t-0 sm:col-span-3 sm:grid-cols-subgrid dark:border-neutral-800"
    >
      <span>
        <Badge tone="neutral">Questions</Badge>
      </span>
      <span className="min-w-0">
        <span id={titleId} className="block font-medium">
          {left} {left === 1 ? "question" : "questions"} this week
        </span>
        <span className="block text-sm text-neutral-600 dark:text-neutral-400">
          One at a time, the most useful first.
        </span>
      </span>
      <Link
        to="/review"
        aria-describedby={titleId}
        className={`${secondaryLinkClass} col-span-2 sm:col-span-1`}
      >
        Answer
      </Link>
    </li>
  );
}

/** One column for the kind badges, as wide as the widest one shown: no fixed slot (UI-6.1, issue 247). */
function Rows({ label, children }: { label: string; children: ReactNode }) {
  return (
    <ul aria-label={label} className="sm:grid sm:grid-cols-[max-content_1fr_auto] sm:gap-x-3">
      {children}
    </ul>
  );
}

const rowKey = (item: InboxItem) => `${item.kind}-${item.action_route}-${item.created_at}`;

/** The queues that wait on their own pages: reachable from here, but not counted. */
function CanWait({ items }: { items: InboxItem[] }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  if (items.length === 0) return null;
  return (
    <div className="mt-3 border-t border-neutral-200 pt-1 dark:border-neutral-800">
      <Button
        variant="ghost"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => setOpen(!open)}
      >
        {open ? "Hide what can wait" : `Can wait (${items.length})`}
      </Button>
      {open ? (
        <div id={id}>
          <p className="mb-1 text-sm text-neutral-600 dark:text-neutral-400">
            Each has its own page. The week&apos;s questions are chosen from some of them.
          </p>
          <Rows label="Can wait">
            {items.map((item) => (
              <Row key={rowKey(item)} item={item} phoneHidden={false} />
            ))}
          </Rows>
        </div>
      ) : null}
    </div>
  );
}

/**
 * Needs you: receipts and backups at once, then this week's questions as one row.
 * The other queues are folded away below, uncounted, in the server's order
 * (docs/spec/09, Unified inbox; 10, Home; 22, UI-11).
 *
 * An error is never shown as an empty inbox (D6): "Nothing needs you" is a claim,
 * and during an outage it would be false.
 */
export function InboxList() {
  const inbox = useInbox();
  const { openCapture } = useChrome();
  const [expanded, setExpanded] = useState(false);

  if (inbox.isPending) {
    return (
      <Card>
        <p role="status" className="sr-only">
          Loading what needs you…
        </p>
        <ul aria-hidden="true" className="flex flex-col gap-3">
          {[0, 1, 2].map((i) => (
            <li
              key={i}
              className="h-12 animate-pulse rounded-md bg-neutral-100 dark:bg-neutral-800"
            />
          ))}
        </ul>
      </Card>
    );
  }

  if (inbox.isError) {
    return (
      <Alert tone="error">
        <span className="flex flex-wrap items-center justify-between gap-2">
          <span>Couldn&apos;t load what needs you. {errorMessage(inbox.error)}</span>
          <Button
            variant="secondary"
            disabled={inbox.isFetching}
            onClick={() => void inbox.refetch()}
          >
            Try again
          </Button>
        </span>
      </Alert>
    );
  }

  const { now, left, later, count } = needsYou(inbox.data);
  if (count === 0) {
    const done = (inbox.data.questions?.more ?? 0) > 0;
    return (
      <Card>
        <p className="font-medium">Nothing needs you</p>
        <p className="mt-1 text-sm text-neutral-600 dark:text-neutral-400">
          {done
            ? "This week's questions are done. New ones are chosen on Monday."
            : "Receipts to finish and the week's questions show up here."}
        </p>
        <div className="mt-3 flex flex-wrap gap-3">
          <Button variant="secondary" onClick={openCapture}>
            Capture
          </Button>
          {done ? (
            <Link to="/review" className={secondaryLinkClass}>
              Answer more
            </Link>
          ) : null}
        </div>
        <CanWait items={later} />
      </Card>
    );
  }

  const more = now.length - PHONE_ROWS;
  return (
    <Card>
      <Rows label="Needs you">
        {now.map((item, i) => (
          <Row key={rowKey(item)} item={item} phoneHidden={!expanded && i >= PHONE_ROWS} />
        ))}
        {left > 0 ? <QuestionsRow left={left} /> : null}
      </Rows>
      {more > 0 && !expanded ? (
        <Button variant="ghost" className="mt-2 w-full lg:hidden" onClick={() => setExpanded(true)}>
          See all {now.length}
        </Button>
      ) : null}
      <CanWait items={later} />
      <p className="mt-3 border-t border-neutral-200 pt-3 text-xs text-neutral-600 dark:border-neutral-800 dark:text-neutral-400">
        Receipts come first and leave once they&apos;re done. Everything else is asked a few
        questions at a time, once a week.
      </p>
    </Card>
  );
}

/** Receipts and products being read: above Needs you, not counted in the badge (G1, D21, PD7). */
export function ReadingLine() {
  const inbox = useInbox();
  const reading = inbox.data?.reading;
  if (!reading) return null;
  const overdue = reading.lookups_overdue ?? 0;
  const lookupLine =
    overdue > 0 && reading.lookups_since ? (
      <p
        role="status"
        className="mb-3 rounded-md border border-amber-400 px-3 py-2 text-sm text-amber-900 dark:border-amber-600 dark:text-amber-200"
      >
        {overdue} {overdue === 1 ? "lookup" : "lookups"} waiting for the lookup helper since{" "}
        {formatSince(reading.lookups_since)} ·{" "}
        <Link
          to="/settings/system"
          className={`${tapTarget} rounded-sm font-medium underline ${focusRing}`}
        >
          Check System
        </Link>
      </p>
    ) : null;
  if (readingTotal(reading) === 0) return lookupLine;
  if (reading.stalled) {
    return (
      <>
        {lookupLine}
        <p
          role="status"
          className="mb-3 rounded-md border border-amber-400 px-3 py-2 text-sm text-amber-900 dark:border-amber-600 dark:text-amber-200"
        >
          Reading is taking longer than usual ·{" "}
          <Link
            to="/settings/system"
            className={`${tapTarget} rounded-sm font-medium underline ${focusRing}`}
          >
            Check System
          </Link>
        </p>
      </>
    );
  }
  return (
    <>
      {lookupLine}
      <p role="status" className="mb-3 text-sm text-neutral-600 dark:text-neutral-400">
        {readingSentence(reading)}
      </p>
    </>
  );
}

/** The header's one-line summary (G12); nothing until the inbox answers. */
export function useInboxSummary(): string | null {
  const inbox = useInbox();
  if (!inbox.isSuccess) return null;
  const n = needsYou(inbox.data).count;
  if (n === 0) return "Nothing needs you";
  return `${n} ${n === 1 ? "thing needs" : "things need"} you`;
}
