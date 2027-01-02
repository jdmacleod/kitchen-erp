import { useNavigateWithNotice } from "../../components/Notice";

/** What this hook needs of `usePendingProposals()`, structurally. */
interface PendingQuery {
  data?: { items: { id: string }[] };
  refetch: () => Promise<{ data?: { items: { id: string }[] } | undefined }>;
}

/**
 * Moving through the review queue, which opens the oldest proposal first.
 *
 * `goNext` is for a decision taken — it carries the notice that says what was
 * decided. `goLater` decides nothing: it opens the next proposal and leaves this
 * one in the queue, so one update nobody is sure about cannot hold up the rest
 * (issue 593). Until it existed, only Accept or Reject moved on.
 *
 * `others` is what is left to move on to, so Later can be disabled rather than
 * appearing to act and doing nothing.
 */
export function useReviewQueue(pending: PendingQuery, proposalId: string) {
  const navigateWithNotice = useNavigateWithNotice();
  const others = (pending.data?.items ?? []).filter((p) => p.id !== proposalId);

  const goNext = async (notice: { message: string; productId?: string }) => {
    const refreshed = await pending.refetch();
    const next = refreshed.data?.items.find((p) => p.id !== proposalId);
    const action = notice.productId
      ? { label: "Open it", to: `/catalog/products/${notice.productId}` }
      : undefined;
    if (next)
      void navigateWithNotice(`/catalog/products/review/${next.id}`, {
        tone: "success",
        message: notice.message,
        action,
      });
    else if (notice.productId)
      void navigateWithNotice(`/catalog/products/${notice.productId}`, {
        tone: "success",
        message: notice.message,
      });
    else void navigateWithNotice("/", { tone: "success", message: notice.message });
  };

  const goLater = async () => {
    const refreshed = await pending.refetch();
    const next = (refreshed.data?.items ?? []).find((p) => p.id !== proposalId);
    if (next)
      void navigateWithNotice(`/catalog/products/review/${next.id}`, {
        tone: "info",
        message: "Left for later. It stays in the queue.",
      });
  };

  return { others, goNext, goLater };
}
