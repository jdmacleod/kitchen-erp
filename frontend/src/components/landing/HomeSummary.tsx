import { Link } from "react-router";
import { useShoppingList } from "../../api/shoppingList";
import { useCurrentKitchen } from "../../lib/kitchen";
import { focusRing, tapTarget } from "../ui";
import { useInboxSummary } from "./InboxList";

/**
 * Home's header line (G12, UI-8.21): what needs you, then how much waits on the current
 * kitchen's list, which is a link. Nothing for either until it has answered, and nothing
 * for an empty list.
 */
export function HomeSummary() {
  const summary = useInboxSummary();
  const kitchen = useCurrentKitchen();
  const list = useShoppingList(kitchen.currentId);
  const count = list.data?.unchecked.length ?? 0;
  return (
    <span className="inline-block min-h-5">
      {summary}
      {count > 0 ? (
        <>
          {summary ? " · " : null}
          <Link
            to="/plan/list"
            className={`${tapTarget} rounded-sm underline underline-offset-2 hover:no-underline ${focusRing}`}
          >
            {count} on the list
          </Link>
        </>
      ) : null}
    </span>
  );
}
