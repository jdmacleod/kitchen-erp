import type { PriceChanges } from "../../api/priceChanges";
import { hiddenYardsticks, publishedSentences, yardstickSentence } from "../../lib/cpiWords";
import { formatDate } from "../../lib/format";
import { Disclosure } from "../catalog/fields";
import { Card, sectionHeading } from "../ui";

const muted = "text-neutral-600 dark:text-neutral-400";

/**
 * The Consumer Price Index as context for the total (20, 2Y-2; UI-10.3). The source, the
 * day it was retrieved and the statement BLS asks for show whenever a figure does.
 */
export function CpiContext({ body }: { body: PriceChanges }) {
  const areas = body.cpi;
  if (areas === null) return null; // turned off
  const yardstick = yardstickSentence(areas);
  // Without a total there is nothing for a yardstick to stand beside, so none is missing.
  const hidden = body.total ? hiddenYardsticks(areas) : null;
  return (
    <Card>
      <h2 className={sectionHeading}>The Consumer Price Index, for context</h2>
      {areas.length === 0 ? (
        <p className={`mt-1 text-sm ${muted}`}>
          The figures haven&apos;t been fetched yet. They are asked for within a day.
        </p>
      ) : (
        <>
          {yardstick ? <p className="mt-2 text-sm">{yardstick}</p> : null}
          {hidden ? <p className={`mt-2 text-sm ${muted}`}>{hidden}</p> : null}
          {publishedSentences(areas).map((sentence) => (
            <p key={sentence} className="mt-2 text-sm">
              {sentence}
            </p>
          ))}
          <p className={`mt-3 text-xs ${muted}`}>
            Source: US Bureau of Labor Statistics, retrieved {formatDate(areas[0].retrieved_at)}.
            BLS.gov cannot vouch for the data or analyses derived from these data after the data
            have been retrieved from BLS.gov.
          </p>
        </>
      )}
      <Disclosure summary="About these figures">
        <ul className={`flex list-disc flex-col gap-1 pl-5 text-sm ${muted}`}>
          <li>The CPI includes sales tax. Your figures don&apos;t.</li>
          <li>
            The CPI covers what an average household buys at many stores. Yours cover what you
            bought at least twice.
          </li>
          <li>Figures for one area are less steady than those for the US.</li>
          <li>
            This server asks BLS for them at most once a day. That tells BLS the area you chose, and
            nothing else about you.
          </li>
        </ul>
      </Disclosure>
    </Card>
  );
}
