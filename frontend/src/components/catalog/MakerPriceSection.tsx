import { useId } from "react";
import type { MakerPage } from "../../api/proposals";
import { showPrice } from "../../pages/catalog/reviewValues";

/** What the maker sells it for: for reference, with nothing to record (04, 2M; issue 683). */
export function MakerPriceSection({
  maker,
  headingClass,
}: {
  maker?: MakerPage | null;
  headingClass: string;
}) {
  const id = useId();
  if (!maker?.price) return null;
  return (
    <section aria-labelledby={id}>
      <h2 id={id} className={headingClass}>
        Price
      </h2>
      <p className="text-sm">
        {maker.name} sells it for {showPrice(maker.price)}. This is kept for reference and is never
        compared with your stores&rsquo; prices.
      </p>
    </section>
  );
}
