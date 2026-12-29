import { useRef } from "react";
import { errorMessage } from "../../api/client";
import { useAddItem, useShoppingList } from "../../api/shoppingList";
import { Button } from "../ui";

/**
 * "Add to list" on one of this week's offers (UI-9.1): one tap adds the linked product to
 * the kitchen's list, and the button turns into "On the list" in place. It reads so from
 * the start when the product is waiting there already, so a deal isn't added twice.
 */
export function AddOfferToList({
  homeBaseId,
  product,
}: {
  homeBaseId: string;
  product: { id: string; name: string };
}) {
  const list = useShoppingList(homeBaseId);
  const add = useAddItem();
  const place = useRef<HTMLSpanElement>(null);
  const waiting = list.data?.unchecked.some((item) => item.product?.id === product.id) ?? false;

  const onAdd = () =>
    add.mutate(
      { home_base_id: homeBaseId, kind: "product", product_id: product.id },
      // The button goes, so focus stays on the line rather than falling to the page.
      { onSuccess: () => place.current?.focus() },
    );

  return (
    <span
      ref={place}
      role="status"
      tabIndex={-1}
      className="inline-flex flex-wrap items-center gap-2 rounded-sm focus:outline-none"
    >
      {waiting || add.isSuccess ? (
        <span className="inline-flex min-h-11 items-center text-xs text-neutral-600 lg:min-h-8 dark:text-neutral-400">
          On the list
        </span>
      ) : (
        <Button
          variant="ghost"
          className="min-h-11 px-2 text-xs lg:min-h-8"
          disabled={add.isPending}
          aria-label={`Add to list: ${product.name}`}
          onClick={onAdd}
        >
          {add.isPending ? "Adding…" : "Add to list"}
        </Button>
      )}
      {add.isError ? (
        <span className="text-xs text-red-800 dark:text-red-300">
          Couldn&apos;t add it: {errorMessage(add.error)}
        </span>
      ) : null}
    </span>
  );
}
