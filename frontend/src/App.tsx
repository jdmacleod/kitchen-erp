import { Route, Routes } from "react-router";
import { AuthBridge } from "./auth/AuthBridge";
import { RequireAdmin } from "./auth/RequireAdmin";
import { RequireAuth } from "./auth/RequireAuth";
import { AppShell } from "./components/AppShell";
import { FOOTER_SECTIONS, MAIN_SECTIONS } from "./components/Nav";
import { RedirectTo } from "./components/RedirectTo";
import { ClipPage } from "./pages/capture/ClipPage";
import { CatalogCleanupPage } from "./pages/catalog/CatalogCleanupPage";
import { IngredientDetailPage } from "./pages/catalog/IngredientDetailPage";
import { IngredientLinkPage } from "./pages/catalog/IngredientLinkPage";
import { IngredientsPage } from "./pages/catalog/IngredientsPage";
import { PhotographProductPage } from "./pages/catalog/PhotographProductPage";
import { PostedPricesPage } from "./pages/catalog/PostedPricesPage";
import { ProductDetailPage } from "./pages/catalog/ProductDetailPage";
import { ProductReviewPage } from "./pages/catalog/ProductReviewPage";
import { ProductsPage } from "./pages/catalog/ProductsPage";
import { PostedPricesInUsePage } from "./pages/cook/PostedPricesInUsePage";
import { RecipeDetailPage } from "./pages/cook/RecipeDetailPage";
import { RecipesPage } from "./pages/cook/RecipesPage";
import { ResolveRecipesPage } from "./pages/cook/ResolveRecipesPage";
import { VendorDetailPage } from "./pages/geo/VendorDetailPage";
import { VendorsPage } from "./pages/geo/VendorsPage";
import { HomePage } from "./pages/HomePage";
import { LoginPage } from "./pages/LoginPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { ListPage } from "./pages/plan/ListPage";
import { StopPage } from "./pages/plan/StopPage";
import { TripDetailPage } from "./pages/plan/TripDetailPage";
import { TripsPage } from "./pages/plan/TripsPage";
import { ComparePage } from "./pages/pricebook/ComparePage";
import { NeedsBridgePage } from "./pages/pricebook/NeedsBridgePage";
import { NewPurchasePage } from "./pages/purchases/NewPurchasePage";
import { OfferQueuePage } from "./pages/purchases/OfferQueuePage";
import { PriceChangesPage } from "./pages/purchases/PriceChangesPage";
import { PurchaseDetailPage } from "./pages/purchases/PurchaseDetailPage";
import { PurchasesPage } from "./pages/purchases/PurchasesPage";
import { ReceiptsPage } from "./pages/purchases/ReceiptsPage";
import { RecheckPage } from "./pages/purchases/RecheckPage";
import { RereadPage } from "./pages/purchases/RereadPage";
import { ShelfPricePage } from "./pages/purchases/ShelfPricePage";
import { ToIdentifyPage } from "./pages/purchases/ToIdentifyPage";
import { WeeklyReviewPage } from "./pages/review/WeeklyReviewPage";
import { CapturePage } from "./pages/settings/CapturePage";
import { HomeBasesPage } from "./pages/settings/HomeBasesPage";
import { SystemPage } from "./pages/settings/SystemPage";
import { TokensPage } from "./pages/settings/TokensPage";
import { UsersPage } from "./pages/settings/UsersPage";

/** Old paths and where they now live (docs/spec/09, Routes); parameters carry over. */
export const REDIRECTS: { from: string; to: string; query?: Record<string, string> }[] = [
  { from: "/purchases", to: "/shop/purchases" },
  { from: "/purchases/new", to: "/shop/purchases/new" },
  { from: "/purchases/:id", to: "/shop/purchases/:id" },
  { from: "/receipts", to: "/shop/receipts" },
  { from: "/to-identify", to: "/shop/receipts/identify" },
  { from: "/prices/new", to: "/shop/shelf-prices" },
  // Compare moved to Plan with 4A (09, Routes; L4); both old paths carry their parameters.
  { from: "/compare", to: "/plan/compare" },
  { from: "/shop/compare", to: "/plan/compare" },
  { from: "/ingredients", to: "/catalog/ingredients" },
  { from: "/ingredients/:id", to: "/catalog/ingredients/:id" },
  { from: "/products", to: "/catalog/products" },
  { from: "/products/:id", to: "/catalog/products/:id" },
  { from: "/vendors", to: "/catalog/vendors" },
  { from: "/vendors/:id", to: "/catalog/vendors/:id" },
  { from: "/map", to: "/catalog/vendors", query: { view: "map" } },
  { from: "/price-book/needs-bridge", to: "/catalog/bridges" },
  { from: "/settings/home-bases", to: "/settings/kitchens" },
  // Reserved as a page, became a filter (09, Routes; UI-7.1).
  { from: "/cook/costing", to: "/cook/recipes", query: { completeness: "incomplete" } },
];

/**
 * A section's own path ("/settings", typed or trimmed from a URL) opens the
 * section's first page, the same place its sidebar entry goes, instead of Not found.
 */
export const SECTION_ROOTS: { from: string; to: string }[] = [
  ...MAIN_SECTIONS,
  ...FOOTER_SECTIONS,
].flatMap((section) => (section.prefix ? [{ from: section.prefix, to: section.to }] : []));

/**
 * Route table (docs/spec/09-information-architecture.md, Routes). Mounted inside a
 * router and a QueryClientProvider by main.tsx and the tests.
 */
export function App() {
  return (
    <>
      <AuthBridge />
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        {/* The bookmarklet's window: no app chrome, and it signs in inside itself (2M). */}
        <Route path="/capture/clip" element={<ClipPage />} />
        <Route element={<RequireAuth />}>
          <Route element={<AppShell />}>
            <Route index element={<HomePage />} />

            {/* The weekly review (22, UI-11), reached from Home. */}
            <Route path="/review" element={<WeeklyReviewPage />} />

            {/* Cook (07, 3E). The resolve page is reached from the inbox, not the nav. */}
            <Route path="/cook/recipes" element={<RecipesPage />} />
            <Route path="/cook/recipes/resolve" element={<ResolveRecipesPage />} />
            <Route path="/cook/recipes/posted-prices" element={<PostedPricesInUsePage />} />
            <Route path="/cook/recipes/:id" element={<RecipeDetailPage />} />

            {/* Shop */}
            <Route path="/shop/purchases" element={<PurchasesPage />} />
            <Route path="/shop/purchases/new" element={<NewPurchasePage />} />
            <Route path="/shop/purchases/:id" element={<PurchaseDetailPage />} />
            <Route path="/shop/purchases/:id/reread" element={<RereadPage />} />
            <Route path="/shop/receipts" element={<ReceiptsPage />} />
            <Route path="/shop/receipts/identify" element={<ToIdentifyPage />} />
            {/* Drafts read with older line rules, reached from the inbox (issue 382). */}
            <Route path="/shop/receipts/recheck" element={<RecheckPage />} />
            <Route path="/shop/shelf-prices" element={<ShelfPricePage />} />
            <Route path="/shop/price-changes" element={<PriceChangesPage />} />
            <Route path="/shop/offers/match" element={<OfferQueuePage />} />

            {/* Plan (17, 4A–4B). The stop screen fills in with 4C. */}
            <Route path="/plan/list" element={<ListPage />} />
            <Route path="/plan/trips" element={<TripsPage />} />
            <Route path="/plan/trips/:id" element={<TripDetailPage />} />
            <Route path="/plan/trips/:id/stop/:seq" element={<StopPage />} />
            <Route path="/plan/compare" element={<ComparePage />} />

            {/* Catalog */}
            <Route path="/catalog/ingredients" element={<IngredientsPage />} />
            <Route path="/catalog/ingredients/link" element={<IngredientLinkPage />} />
            <Route path="/catalog/cleanup" element={<CatalogCleanupPage />} />
            <Route path="/catalog/ingredients/:id" element={<IngredientDetailPage />} />
            <Route path="/catalog/products" element={<ProductsPage />} />
            <Route path="/catalog/products/review/:id" element={<ProductReviewPage />} />
            <Route path="/catalog/products/photograph" element={<PhotographProductPage />} />
            <Route path="/catalog/products/posted-prices" element={<PostedPricesPage />} />
            <Route path="/catalog/products/:id" element={<ProductDetailPage />} />
            <Route path="/catalog/vendors" element={<VendorsPage />} />
            <Route path="/catalog/vendors/:id" element={<VendorDetailPage />} />
            <Route path="/catalog/bridges" element={<NeedsBridgePage />} />

            {/* Settings */}
            <Route path="/settings/kitchens" element={<HomeBasesPage />} />
            <Route
              path="/settings/users"
              element={
                <RequireAdmin>
                  <UsersPage />
                </RequireAdmin>
              }
            />
            <Route path="/settings/tokens" element={<TokensPage />} />
            <Route path="/settings/system" element={<SystemPage />} />
            <Route path="/settings/capture" element={<CapturePage />} />

            {SECTION_ROOTS.map(({ from, to }) => (
              <Route key={from} path={from} element={<RedirectTo to={to} />} />
            ))}

            {/* Retired paths, kept as redirects for at least one release. */}
            {REDIRECTS.map(({ from, to, query }) => (
              <Route key={from} path={from} element={<RedirectTo to={to} query={query} />} />
            ))}

            <Route path="*" element={<NotFoundPage />} />
          </Route>
        </Route>
      </Routes>
    </>
  );
}
