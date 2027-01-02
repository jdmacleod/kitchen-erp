import { useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import { productTitle, useUnits } from "../../api/catalog";
import { isApiError } from "../../api/client";
import { useNeedsBridge, type NeedsBridgeItem } from "../../api/pricebook";
import { useProposal } from "../../api/proposals";
import { resolvedSentence, useResolveQueue, type ResolveProposal } from "../../api/recipes";
import { useToIdentify } from "../../api/toIdentify";
import type { WeeklyQuestion } from "../../api/weeklyReview";
import { ProposalReview } from "../../pages/catalog/ProductReviewPage";
import { ResolveRow } from "../cook/ResolveRow";
import { LoadFailed } from "../LoadFailed";
import type { NoticeData } from "../Notice";
import { QuickPackEditor } from "../pricebook/QuickPackEditor";
import { WeighOnePanel } from "../pricebook/WeighOnePanel";
import type { Offer } from "../purchases/AnsweredOffers";
import { GroupCard } from "../purchases/IdentifyGroup";
import { Button, Card, focusRing, tapTarget } from "../ui";

const muted = "text-neutral-600 dark:text-neutral-400";

interface AnswerProps {
  question: WeeklyQuestion;
  /** Answered here. The notice says what was done, unless the answer already said so. */
  onAnswered: (notice?: NoticeData, offer?: Offer | null) => void;
  /** Only part of it was: what that teaches is offered, and the question stays. */
  onPartly: (offer: Offer | null) => void;
  /** Its own page no longer has it: answered there, or by someone else. */
  onGone: () => void;
}

/** What the question's page answered: still on its way, failed, or without this question. */
function Waiting({
  query,
  what,
  onGone,
}: {
  query: {
    isPending: boolean;
    isError: boolean;
    isFetching: boolean;
    error: unknown;
    refetch: () => unknown;
  };
  what: string;
  onGone: () => void;
}) {
  if (query.isError) return <LoadFailed query={query} what={what} />;
  if (query.isPending || query.isFetching)
    return (
      <p role="status" className={`text-sm ${muted}`}>
        Loading…
      </p>
    );
  return <AlreadyAnswered onGone={onGone} />;
}

function AlreadyAnswered({ onGone }: { onGone: () => void }) {
  return (
    <div className="flex flex-wrap items-center gap-3 text-sm">
      <p role="status">This one was already answered.</p>
      <Button variant="secondary" onClick={onGone}>
        Next question
      </Button>
    </div>
  );
}

function IdentifyAnswer({ question, onAnswered, onPartly, onGone }: AnswerProps) {
  const queue = useToIdentify();
  const navigate = useNavigate();
  const group = queue.data?.find((g) => `${g.vendor.id} ${g.raw_text_norm}` === question.subject);
  if (!group) return <Waiting query={queue} what="the receipt lines" onGone={onGone} />;
  return (
    <Card>
      <GroupCard
        group={group}
        index={0}
        // With some lines answered, the card starts again on those left.
        key={group.lines.map((l) => l.line_id).join()}
        onAnswered={(offer, rest) => (rest ? onPartly(offer) : onAnswered(undefined, offer))}
        onWording={(wording) =>
          void navigate(`/shop/receipts/identify?q=${encodeURIComponent(wording)}`)
        }
      />
    </Card>
  );
}

function ProposalAnswer({ question, onAnswered, onGone }: AnswerProps) {
  const proposal = useProposal(question.subject);
  const missing = isApiError(proposal.error) && proposal.error.status === 404;
  // Accepting changes its status before the form has said what it did, so once shown the
  // form stays. When someone else decided it, the line above it offers the way on.
  const pending = proposal.data?.status === "pending";
  const [shown, setShown] = useState(pending);
  if (pending && !shown) setShown(true);
  if (missing || !proposal.data || !(pending || shown))
    return (
      <Waiting
        query={missing ? { ...proposal, isError: false, isFetching: false } : proposal}
        what="the product"
        onGone={onGone}
      />
    );
  return (
    <>
      {pending ? null : <AlreadyAnswered onGone={onGone} />}
      <ProposalReview
        key={`${proposal.data.id} ${proposal.data.chosen_size ?? ""}`}
        proposal={proposal.data}
        onDecided={onAnswered}
      />
    </>
  );
}

function PackForm({
  item,
  onAnswered,
}: { item: NeedsBridgeItem } & Pick<AnswerProps, "onAnswered">) {
  const units = useUnits().data ?? [];
  const { product, ingredient } = item;
  const title = productTitle(product);
  // A pack counted in pieces is priced through what one piece weighs (issue 357).
  const inPieces =
    units.find((u) => u.code === product.pack_unit)?.dimension === "count" &&
    ingredient.canonical_unit !== "each";
  const [weighing, setWeighing] = useState(false);
  const saved = (message: string) => onAnswered({ tone: "success", message });
  return (
    <Card>
      <p className={`text-sm ${muted}`}>
        Its prices can&rsquo;t be compared until the pack has a size.{" "}
        <Link
          to={`/catalog/products/${product.id}`}
          className={`${tapTarget} rounded-sm underline ${focusRing}`}
        >
          Open the product
        </Link>
      </p>
      {weighing ? (
        <WeighOnePanel
          ingredientId={ingredient.id}
          name={ingredient.name}
          canonicalUnit={ingredient.canonical_unit}
          onDone={() => saved(`Saved what one ${ingredient.name} weighs.`)}
          onCancel={() => setWeighing(false)}
        />
      ) : (
        <>
          <QuickPackEditor
            productId={product.id}
            title={title}
            canonicalUnit={ingredient.canonical_unit}
            focusFirst={false}
            onSaved={() => saved(`Saved the pack for ${title}.`)}
          />
          {inPieces ? (
            <Button variant="secondary" className="self-start" onClick={() => setWeighing(true)}>
              Weigh one instead
            </Button>
          ) : null}
        </>
      )}
    </Card>
  );
}

function PackAnswer({ question, onAnswered, onGone }: AnswerProps) {
  const list = useNeedsBridge();
  const item = list.data?.find((i) => i.product.id === question.subject && i.status === "no_pack");
  if (!item) return <Waiting query={list} what="the product" onGone={onGone} />;
  return <PackForm item={item} onAnswered={onAnswered} />;
}

function RecipeNameAnswer({ question, onAnswered, onGone }: AnswerProps) {
  const queue = useResolveQueue();
  const [asked, setAsked] = useState<ResolveProposal[] | null>(null);
  const item = queue.data?.items.find((i) => i.name_norm === question.subject);
  if (!item) return <Waiting query={queue} what="the recipe names" onGone={onGone} />;
  return (
    <Card>
      <ul aria-label="Recipe name">
        <ResolveRow
          item={item}
          proposals={asked ?? item.proposals}
          modelConfigured={queue.data?.model_configured ?? false}
          onAsked={setAsked}
          onResolved={(decision) =>
            onAnswered({
              tone: "success",
              message: resolvedSentence(item.raw_names[0] ?? item.name_norm, decision),
            })
          }
        />
      </ul>
    </Card>
  );
}

const ANSWERS: Record<WeeklyQuestion["kind"], (props: AnswerProps) => ReactNode> = {
  identify: IdentifyAnswer,
  proposal: ProposalAnswer,
  pack: PackAnswer,
  recipe_name: RecipeNameAnswer,
};

/** One question, answered with the same form as on its own page (UI-11.3). */
export function QuestionCard(props: AnswerProps) {
  const Answer = ANSWERS[props.question.kind];
  return <Answer {...props} />;
}
