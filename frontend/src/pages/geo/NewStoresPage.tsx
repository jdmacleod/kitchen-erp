import { useRef, useState } from "react";
import { Link } from "react-router";
import { errorMessage } from "../../api/client";
import { useStoreProposals, type StoreProposal } from "../../api/storeProposals";
import { NewStoreForm, startingDraft, type NewStoreDraft } from "../../components/geo/NewStoreForm";
import { useNotice } from "../../components/Notice";
import {
  Alert,
  Button,
  Card,
  EmptyState,
  PageHeader,
  secondaryLinkClass,
  sectionHeading,
} from "../../components/ui";
import { formatDate } from "../../lib/format";
import { usePageTitle } from "../../lib/usePageTitle";

const nameOf = (p: StoreProposal) => p.fields.name?.value ?? "Store with no name yet";

/** "2 receipts, the first from Jan 2, 2027". */
function receiptsLine(p: StoreProposal): string {
  const days = p.receipts.map((r) => r.at).sort();
  if (days.length === 0) return "";
  return days.length === 1
    ? `1 receipt, from ${formatDate(days[0])}`
    : `${days.length} receipts, the first from ${formatDate(days[0])}`;
}

/**
 * New stores a phone reported (docs/spec/19, 6D), one open at a time. A receipt
 * never waits for this page: it can be reviewed and given a store at any time.
 */
export function NewStoresPage() {
  usePageTitle("New stores");
  const proposals = useStoreProposals();
  const notice = useNotice();
  const heading = useRef<HTMLDivElement>(null);
  const [chosen, setChosen] = useState<string | null>(null);
  const [drafts, setDrafts] = useState<Partial<Record<string, NewStoreDraft>>>({});
  const items = proposals.data ?? [];
  const open = items.find((p) => p.id === chosen) ?? items.at(0);

  return (
    <>
      <PageHeader
        title="New stores"
        description="Stores reported from a phone that you don't have yet. Check what was filled in; nothing is added until you say so."
      />
      <div ref={heading} tabIndex={-1} className="flex flex-col gap-4 outline-none">
        {proposals.isPending ? (
          <p role="status" className="text-sm text-neutral-600 dark:text-neutral-400">
            Loading…
          </p>
        ) : proposals.isError ? (
          <Alert tone="error">{errorMessage(proposals.error)}</Alert>
        ) : items.length === 0 ? (
          <EmptyState
            title="No new stores waiting"
            action={
              <Link to="/" className={secondaryLinkClass}>
                Back to Home
              </Link>
            }
          >
            Choose New store when you scan a receipt on the phone, and it appears here once the
            receipt is read.
          </EmptyState>
        ) : null}
        {items.map((p) => (
          <Card key={p.id}>
            <section aria-label={nameOf(p)} className="flex flex-col gap-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="min-w-0">
                  <h2 className={`${sectionHeading} break-words`}>{nameOf(p)}</h2>
                  <p className="text-sm text-neutral-600 dark:text-neutral-400">
                    {receiptsLine(p)}
                  </p>
                </div>
                {p === open ? null : (
                  <Button variant="secondary" onClick={() => setChosen(p.id)}>
                    Review
                  </Button>
                )}
              </div>
              {p === open ? (
                <NewStoreForm
                  proposal={p}
                  draft={drafts[p.id] ?? startingDraft(p)}
                  onDraft={(change) =>
                    setDrafts((all) => ({ ...all, [p.id]: change(all[p.id] ?? startingDraft(p)) }))
                  }
                  onDecided={(message, store) => {
                    notice.show({
                      tone: "success",
                      message,
                      action: store && {
                        label: "Open the vendor",
                        to: `/catalog/vendors/${store.vendor_id}`,
                      },
                    });
                    // The form that had focus is gone with its store.
                    heading.current?.focus();
                  }}
                />
              ) : null}
            </section>
          </Card>
        ))}
      </div>
    </>
  );
}
