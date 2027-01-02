import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { errorMessage } from "../../api/client";
import {
  useLeaveQuestion,
  useSkipQuestion,
  useTenMore,
  useWeeklyReview,
  type QuestionKind,
  type WeeklyQuestion,
  type WeeklyReview,
} from "../../api/weeklyReview";
import { LoadFailed } from "../../components/LoadFailed";
import { useNotice, type NoticeData } from "../../components/Notice";
import { AnsweredOffers, type Offer } from "../../components/purchases/AnsweredOffers";
import { QuestionCard } from "../../components/review/QuestionCard";
import {
  Alert,
  Button,
  EmptyState,
  PageHeader,
  focusRing,
  secondaryLinkClass,
  sectionHeading,
} from "../../components/ui";
import { usePageTitle } from "../../lib/usePageTitle";

const muted = "text-neutral-600 dark:text-neutral-400";

const ASKS: Record<QuestionKind, (title: string) => string> = {
  identify: (t) => `What is “${t}”?`,
  proposal: (t) => `Add or update “${t}”?`,
  pack: (t) => `What size is the pack of ${t}?`,
  recipe_name: (t) => `Which ingredient is “${t}”?`,
};

const left = (n: number) => (n === 1 ? "1 question left" : `${n} questions left`);

/** Nothing left of this week's questions: said plainly, with more only for who wants it. */
function Finished({
  review,
  heading,
}: {
  review: WeeklyReview;
  heading: React.Ref<HTMLDivElement>;
}) {
  const more = useTenMore();
  const { older } = review;
  return (
    <div ref={heading} tabIndex={-1} className="flex flex-col gap-4 outline-none">
      <EmptyState
        title={review.more > 0 ? "That's all for this week" : "Nothing left to ask"}
        action={
          <div className="flex flex-wrap justify-center gap-3">
            {review.more > 0 ? (
              <Button variant="secondary" disabled={more.isPending} onClick={() => more.mutate()}>
                {more.isPending
                  ? "Choosing…"
                  : review.more >= 10
                    ? "Ten more"
                    : `${review.more} more`}
              </Button>
            ) : null}
            <Link to="/" className={secondaryLinkClass}>
              Back to Home
            </Link>
          </div>
        }
      >
        {review.more > 0
          ? "The rest can wait. New questions are chosen on Monday."
          : "Every question has an answer, or was put off until next week."}
        {older > 0
          ? ` ${older === 1 ? "1 older question waits on its own page" : `${older} older questions wait on their own pages`}.`
          : ""}
      </EmptyState>
      {more.isError ? <Alert tone="error">{errorMessage(more.error)}</Alert> : null}
    </div>
  );
}

/**
 * The weekly review (docs/spec/22, UI-11): this week's questions, one at a time, each
 * answered with its own page's form. Skip puts one off until the next week.
 */
export function WeeklyReviewPage() {
  usePageTitle("This week's questions");
  const review = useWeeklyReview();
  const leave = useLeaveQuestion();
  const skip = useSkipQuestion();
  const notice = useNotice();
  const [offer, setOffer] = useState<Offer | null>(null);
  // Questions found already answered: never asked again here, whatever a late read says.
  const [gone, setGone] = useState<string[]>([]);
  const items = (review.data?.items ?? []).filter((q) => !gone.includes(q.id));
  const question = items.at(0);

  // After an answer the next question is where the work goes on: its heading takes focus.
  const heading = useRef<HTMLDivElement>(null);
  const moved = useRef(false);
  const shown = question?.id ?? null;
  useEffect(() => {
    if (!moved.current) return;
    moved.current = false;
    heading.current?.focus();
    window.scrollTo({ top: 0 });
  }, [shown]);

  const next = (q: WeeklyQuestion) => {
    moved.current = true;
    skip.reset();
    void leave(q.id);
  };
  const answered = (q: WeeklyQuestion, said?: NoticeData, code?: Offer | null) => {
    if (said) notice.show(said);
    setOffer(code ?? null);
    next(q);
  };

  return (
    <>
      <PageHeader
        title="This week's questions"
        description="At most ten a week, the most useful first. What you skip comes back next week."
      />
      <Link
        to="/"
        className={`mb-4 inline-flex min-h-11 items-center self-start text-sm underline lg:hidden ${focusRing}`}
      >
        Back to Home
      </Link>
      {offer ? <AnsweredOffers offer={offer} onChange={setOffer} /> : null}
      {review.isPending ? (
        <p role="status" className={`text-sm ${muted}`}>
          Loading…
        </p>
      ) : review.isError && !review.data ? (
        <LoadFailed query={review} what="this week's questions" />
      ) : question ? (
        <section aria-labelledby="question" className="flex flex-col gap-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div ref={heading} tabIndex={-1} className="min-w-0 outline-none">
              <h2 id="question" className={`${sectionHeading} wrap-anywhere`}>
                {ASKS[question.kind](question.title)}
              </h2>
              <p className={`text-sm ${muted}`}>
                {[left(items.length), question.where, question.why].filter(Boolean).join(" · ")}
              </p>
            </div>
            <Button
              variant="secondary"
              disabled={skip.isPending}
              onClick={() => skip.mutate(question.id, { onSuccess: () => next(question) })}
            >
              {skip.isPending ? "Skipping…" : "Skip until next week"}
            </Button>
          </div>
          {skip.isError ? <Alert tone="error">{errorMessage(skip.error)}</Alert> : null}
          <QuestionCard
            key={question.id}
            question={question}
            onAnswered={(said, code) => answered(question, said, code)}
            onPartly={setOffer}
            onGone={() => {
              setGone([...gone, question.id]);
              next(question);
            }}
          />
        </section>
      ) : (
        <Finished review={review.data} heading={heading} />
      )}
    </>
  );
}
