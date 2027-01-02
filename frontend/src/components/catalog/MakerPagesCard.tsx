import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { proposalKeys, type MakerPage } from "../../api/proposals";
import { formatDate } from "../../lib/format";
import { showPrice } from "../../pages/catalog/reviewValues";
import { LoadFailed } from "../LoadFailed";
import { Card, focusRing, sectionHeading } from "../ui";

type SavedMakerPage = MakerPage & { last_captured_at: string };

/** The product's pages on its maker's site, with the maker's price for reference (04, 2M;
 * issue 683). Nothing when there are none. */
export function MakerPagesCard({ productId }: { productId: string }) {
  const pages = useQuery({
    queryKey: [...proposalKeys.all, "maker-pages", productId],
    queryFn: () =>
      api<{ items: SavedMakerPage[] }>(`/products/${encodeURIComponent(productId)}/maker-pages`),
    select: (data) => data.items,
  });
  if (pages.isError) return <LoadFailed query={pages} what="the maker's page" />;
  if (!pages.data || pages.data.length === 0) return null;
  return (
    <Card>
      <h2 className={`${sectionHeading} mb-1`}>From the maker</h2>
      <ul className="flex flex-col gap-2 text-sm">
        {pages.data.map((p) => (
          <li key={p.url}>
            <a
              href={p.url}
              target="_blank"
              rel="noreferrer"
              className={`inline-flex min-h-11 items-center rounded-sm font-medium underline lg:min-h-9 ${focusRing}`}
            >
              {p.name}&rsquo;s page
            </a>
            <p className="text-neutral-600 dark:text-neutral-400">
              {p.price
                ? `The maker's own price was ${showPrice(p.price)}. Not a store's price. `
                : ""}
              Saved {formatDate(p.last_captured_at)}.
              {p.bought_at ? ` You buy it at ${p.bought_at.name}.` : ""}
            </p>
          </li>
        ))}
      </ul>
    </Card>
  );
}
