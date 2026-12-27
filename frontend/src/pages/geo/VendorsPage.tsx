import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { errorMessage } from "../../api/client";
import {
  VENDOR_KINDS,
  priceScopeLabel,
  exportUrl,
  geoErrorMessage,
  isIntegrationDisabled,
  useAdoptOsm,
  useExportSummary,
  useHomeBases,
  useOsmCandidates,
  useVendors,
  vendorKindLabel,
  type ExportFormat,
  type ExportMode,
  type OsmCandidate,
  type VendorListItem,
  type VendorKind,
  type Vendor,
} from "../../api/geo";
import { useSuggestionSummary } from "../../api/suggestions";
import { Badge, SelectField } from "../../components/catalog/fields";
import { Dialog, type FocusOnClose } from "../../components/Dialog";
import { AddVendorDrawer } from "../../components/geo/AddVendorDrawer";
import { SuggestionReviewDrawer } from "../../components/geo/SuggestionReviewDrawer";
import { VendorImportDrawer } from "../../components/geo/VendorImportDrawer";
import { MoreActionsDialog } from "../../components/MoreActionsDialog";
import { useNotice } from "../../components/Notice";
import { SegmentedControl } from "../../components/SegmentedControl";
import {
  Alert,
  Button,
  Card,
  EmptyState,
  focusRing,
  PageHeader,
  primaryLinkClass,
  secondaryLinkClass,
  sectionHeading,
  tapTarget,
} from "../../components/ui";
import { formatDate } from "../../lib/format";
import { describeOpeningHours } from "../../lib/openingHours";
import { LG_QUERY, useMediaQuery } from "../../lib/useMediaQuery";
import { usePageTitle } from "../../lib/usePageTitle";
import { useSearchText } from "../../lib/useSearchText";
import { MapPage } from "./MapPage";

const KIND_OPTIONS: { value: VendorKind | ""; label: string }[] = [
  { value: "", label: "All" },
  { value: "chain", label: "Chains" },
  { value: "independent", label: "Independents" },
  { value: "market", label: "Markets" },
  { value: "stand", label: "Stands" },
];
const isKind = (v: string | null): v is VendorKind => VENDOR_KINDS.includes(v as VendorKind);
const muted = "text-neutral-600 dark:text-neutral-400";

/**
 * Vendors (docs/spec/10): search, the kind control and the list/map toggle, all
 * kept in the URL (`?view=map`, T9). The map view keeps every map function,
 * including dropping a pin to create a vendor and its location in one act.
 */
/**
 * What happens to a vendor the moment it is created: the row takes focus if it
 * is in the list, and the Notice says the one thing a new vendor still needs
 * (G10).
 *
 * Whether the row is in the list comes from the refetched data, which is a fact.
 * The focus itself is claimed by the row's own ref, which React runs exactly
 * when the element is in the DOM, so neither depends on the order the two
 * arrive in. `returnFocus` is "caller" because the drawer's cleanup is a passive
 * effect and runs *after* that ref: without it the drawer would take focus
 * straight back to "Add vendor". Either the row or the Notice's action always
 * takes focus, so nothing is left unfocused.
 */
function useNewVendor(
  q: string,
  includeInactive: boolean,
  view: "list" | "map",
  kind: VendorKind | "",
  /** Whether the create drawer is open, so the focus flag resets on each open. */
  adding: boolean,
) {
  // The same query VendorList reads: TanStack keys by its arguments, so this
  // shares that cache rather than making a second request.
  const vendors = useVendors(q, includeInactive);
  const notice = useNotice();
  const [focusRowId, setFocusRowId] = useState<string | null>(null);
  const claimFocus = useCallback((element: HTMLAnchorElement | null) => {
    if (!element) return;
    element.focus();
    setFocusRowId(null);
  }, []);
  const returnFocus = useRef<FocusOnClose>(true);
  // Reset whenever the drawer opens: a dismissal must return focus to whatever
  // opened it, and "caller" from an earlier create would otherwise stand for the
  // rest of the page's life and leave a later Cancel or Escape focusing nothing.
  // In an effect rather than in an open handler, because ?new=1 opens the drawer
  // during render, where a ref must not be written.
  useEffect(() => {
    if (adding) returnFocus.current = true;
  }, [adding]);

  const onCreated = async (vendor: Vendor) => {
    returnFocus.current = "caller";
    const { data } = await vendors.refetch();
    // What the page will *show*, not just what the API returned: VendorList
    // filters by kind on the client, and renders nothing at all in map view, so
    // a vendor can be in the data and still have no row to focus. Getting this
    // wrong loses a keyboard user's place, because `focusAction` below would
    // also decline to focus the Notice.
    const willRender = view === "list" && (!kind || vendor.kind === kind);
    const inList = willRender && (data ?? []).some((v) => v.id === vendor.id);
    if (inList) setFocusRowId(vendor.id);
    notice.show({
      tone: "success",
      message: `Added ${vendor.name}. It can't be chosen for a purchase until it has a location; add one on its page.`,
      action: { label: "Open it", to: `/catalog/vendors/${vendor.id}` },
      focusAction: !inList,
    });
  };

  return { focusRowId, claimFocus, returnFocus, onCreated };
}

export function VendorsPage() {
  const [params, setParams] = useSearchParams();
  const view = params.get("view") === "map" ? "map" : "list";
  const q = params.get("q") ?? "";
  const kind = isKind(params.get("kind")) ? (params.get("kind") as VendorKind) : "";
  const includeInactive = params.get("inactive") === "1";
  const setParam = (key: string, value: string | null) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value) next.set(key, value);
        else next.delete(key);
        return next;
      },
      { replace: true },
    );

  const [adding, setAdding] = useState(false);

  const { focusRowId, claimFocus, returnFocus, onCreated } = useNewVendor(
    q,
    includeInactive,
    view,
    kind,
    adding,
  );

  // The search palette's "Add …" action links here with ?new=1 (UI-2.9): the
  // drawer opens, and the parameter is consumed so Back does not reopen it.
  const askedToAdd = params.get("new") === "1";
  if (askedToAdd && !adding) setAdding(true);
  useEffect(() => {
    if (askedToAdd) setParam("new", null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [askedToAdd]);
  const [finding, setFinding] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [importing, setImporting] = useState(false);
  // The inbox row links here with ?suggestions=1 (design D3).
  const reviewing = params.get("suggestions") === "1";
  const [more, setMore] = useState(false);
  // Below 1024px the three secondary actions share one "More" button (design D15).
  const wide = useMediaQuery(LG_QUERY);
  const secondary = [
    { label: "Find nearby", open: () => setFinding(true) },
    { label: "Export", open: () => setExporting(true) },
    { label: "Import", open: () => setImporting(true) },
  ];

  return (
    <>
      <PageHeader
        title="Vendors"
        description="The shops, markets and stands you buy from, and where they are."
      >
        <div className="flex flex-wrap gap-2">
          {wide ? (
            secondary.map((a) => (
              <Button key={a.label} variant="secondary" onClick={a.open}>
                {a.label}
              </Button>
            ))
          ) : (
            <Button variant="secondary" onClick={() => setMore(true)} aria-haspopup="dialog">
              More actions
            </Button>
          )}
          <Button onClick={() => setAdding(true)}>Add vendor</Button>
        </div>
      </PageHeader>

      <SuggestionsLine onReview={() => setParam("suggestions", "1")} />
      <div className="mb-4">
        <SegmentedControl
          label="View"
          options={[
            { value: "list", label: "List" },
            { value: "map", label: "Map" },
          ]}
          value={view}
          onChange={(v) => setParam("view", v === "map" ? "map" : null)}
        />
      </div>

      {view === "map" ? (
        <MapPage embedded />
      ) : (
        <VendorList
          q={q}
          kind={kind}
          includeInactive={includeInactive}
          setParam={setParam}
          onAdd={() => setAdding(true)}
          focusRowId={focusRowId}
          claimFocus={claimFocus}
        />
      )}

      {adding ? (
        <AddVendorDrawer
          onClose={() => setAdding(false)}
          onCreated={onCreated}
          returnFocus={returnFocus}
        />
      ) : null}
      {finding ? <FindNearbyDialog onClose={() => setFinding(false)} /> : null}
      {exporting ? <ExportDialog onClose={() => setExporting(false)} /> : null}
      {importing ? <VendorImportDrawer onClose={() => setImporting(false)} /> : null}
      {reviewing ? <SuggestionReviewDrawer onClose={() => setParam("suggestions", null)} /> : null}
      {more ? (
        <MoreActionsDialog
          actions={secondary.map((a) => ({
            ...a,
            open: () => {
              setMore(false);
              a.open();
            },
          }))}
          onClose={() => setMore(false)}
        />
      ) : null}
    </>
  );
}

function VendorList({
  q,
  kind,
  includeInactive,
  setParam,
  onAdd,
  focusRowId,
  claimFocus,
}: {
  q: string;
  kind: VendorKind | "";
  includeInactive: boolean;
  setParam: (key: string, value: string | null) => void;
  onAdd: () => void;
  /** The row the page has just created, which focuses as it mounts (G10). */
  focusRowId: string | null;
  claimFocus: (element: HTMLAnchorElement | null) => void;
}) {
  usePageTitle("Vendors");
  // The field and ?q= stay in step (lib/useSearchText).
  const [text, setText] = useSearchText(q, (v) => setParam("q", v));

  const vendors = useVendors(q, includeInactive);
  // The API has no kind filter for vendors, and the list is not paged, so
  // narrowing the loaded list here is exact.
  const items = (vendors.data ?? []).filter((v) => !kind || v.kind === kind);
  const filtered = q !== "" || kind !== "";

  return (
    <>
      <div className="mb-4 flex flex-col gap-3">
        <label htmlFor="vendor-search" className="sr-only">
          Search vendors
        </label>
        <input
          id="vendor-search"
          type="text"
          enterKeyHint="search"
          autoComplete="off"
          maxLength={200}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Search by name"
          className={`min-h-12 w-full rounded-lg border border-neutral-300 bg-white px-4 text-base dark:border-neutral-700 dark:bg-neutral-900 ${focusRing}`}
        />
        <div className="flex flex-wrap items-center justify-between gap-2">
          <SegmentedControl
            label="Kind"
            options={KIND_OPTIONS}
            value={kind}
            onChange={(v) => setParam("kind", v || null)}
          />
          <label className="inline-flex min-h-11 items-center gap-2 text-sm lg:min-h-9">
            <input
              type="checkbox"
              checked={includeInactive}
              onChange={(e) => setParam("inactive", e.target.checked ? "1" : null)}
              className={`size-4 ${focusRing}`}
            />
            Show inactive
          </label>
        </div>
      </div>

      {vendors.isPending ? (
        <p role="status" className={`text-sm ${muted}`}>
          Loading…
        </p>
      ) : vendors.isError ? (
        <Alert tone="error">{errorMessage(vendors.error)}</Alert>
      ) : items.length === 0 ? (
        filtered ? (
          <EmptyState
            title={`No vendors match${q ? ` ‘${q}’` : ""}${kind ? ` among ${KIND_OPTIONS.find((o) => o.value === kind)?.label.toLowerCase()}` : ""}`}
            action={
              <Button
                variant="secondary"
                onClick={() => {
                  setText("");
                  setParam("q", null);
                  setParam("kind", null);
                }}
              >
                Clear filters
              </Button>
            }
          />
        ) : (
          <EmptyState
            title="No vendors yet. Drop a pin on the map"
            action={
              <div className="flex flex-wrap justify-center gap-2">
                <Link to="/catalog/vendors?view=map&place=location" className={primaryLinkClass}>
                  Open the map
                </Link>
                <Button variant="secondary" onClick={onAdd}>
                  Add vendor
                </Button>
              </div>
            }
          >
            A pin names the vendor and its location in one step.
          </EmptyState>
        )
      ) : (
        <ul aria-label="Vendors" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {items.map((v) => (
            <VendorCard
              key={v.id}
              vendor={v}
              claimFocus={v.id === focusRowId ? claimFocus : undefined}
            />
          ))}
        </ul>
      )}
    </>
  );
}

function VendorCard({
  vendor,
  claimFocus,
}: {
  vendor: VendorListItem;
  /** Present on the row the page has just created, which focuses as it mounts (G10). */
  claimFocus?: (element: HTMLAnchorElement | null) => void;
}) {
  const locations = vendor.location_count;
  return (
    <li
      data-testid="vendor-card"
      className="flex flex-col gap-2 rounded-lg border border-neutral-200 bg-white p-4 dark:border-neutral-800 dark:bg-neutral-900"
    >
      <div className="flex items-start justify-between gap-2">
        <Link
          id={`vendor-row-${vendor.id}`}
          ref={claimFocus}
          to={`/catalog/vendors/${vendor.id}`}
          className={`${tapTarget} font-display rounded-sm text-lg leading-snug underline-offset-2 hover:underline ${focusRing}`}
        >
          {vendor.name}
        </Link>
        <Badge>{vendorKindLabel[vendor.kind]}</Badge>
      </div>
      <dl className={`grid gap-0.5 text-sm ${muted}`}>
        <div>
          <dt className="sr-only">Locations</dt>
          <dd>
            {locations === 0
              ? "No locations yet"
              : `${locations} ${locations === 1 ? "location" : "locations"}`}
          </dd>
        </div>
        <div>
          <dt className="sr-only">Last visit</dt>
          <dd>
            {vendor.last_visit ? `Last visit ${formatDate(vendor.last_visit)}` : "Not visited yet"}
          </dd>
        </div>
        <div>
          <dt className="sr-only">Pricing</dt>
          <dd>{priceScopeLabel[vendor.price_scope]}</dd>
        </div>
      </dl>
      {vendor.active ? null : (
        <span>
          <Badge tone="warn">inactive</Badge>
        </span>
      )}
    </li>
  );
}

// --- create -----------------------------------------------------------------

function SuggestionsLine({ onReview }: { onReview: () => void }) {
  const summary = useSuggestionSummary();
  const n = summary.data?.count ?? 0;
  if (n === 0) return null;
  const from = summary.data?.tools.length ? ` from ${summary.data.tools.join(", ")}` : "";
  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-md border border-neutral-200 px-3 py-2 text-sm dark:border-neutral-800">
      <span>
        {n} {n === 1 ? "suggestion" : "suggestions"}
        {from} to review
      </span>
      <Button variant="secondary" onClick={onReview}>
        Review
      </Button>
    </div>
  );
}

/**
 * Download the vendor list as a kitchen-erp-vendors/1 file (1F, design D12).
 * Public is what may be contributed, and says how much of the list that is, so
 * a nearly empty file is explained before it downloads; Household is
 * everything and says to keep it private.
 */
function ExportDialog({ onClose }: { onClose: () => void }) {
  const titleId = useId();
  const summary = useExportSummary(true);
  const formats: ExportFormat[] = ["yaml", "json"];
  const links = (mode: ExportMode, label: string) => (
    <div className="flex flex-wrap gap-2">
      {formats.map((f) => (
        <a
          key={f}
          href={exportUrl(mode, f)}
          download
          className={secondaryLinkClass}
          aria-label={`Download ${label} as ${f.toUpperCase()}`}
        >
          {f.toUpperCase()}
        </a>
      ))}
    </div>
  );
  return (
    <Dialog
      open
      onClose={onClose}
      labelledBy={titleId}
      className="max-h-[80vh] overflow-y-auto p-5"
    >
      <div className="mb-3 flex items-start justify-between gap-3">
        <h2 id={titleId} className={sectionHeading}>
          Export vendors
        </h2>
        <Button variant="ghost" onClick={onClose}>
          Close
        </Button>
      </div>
      <section
        aria-labelledby={`${titleId}-public`}
        className="flex flex-col gap-2 border-b border-neutral-200 pb-4 dark:border-neutral-800"
      >
        <h3 id={`${titleId}-public`} className="font-medium">
          Public
          {summary.data
            ? ` — ${summary.data.public} of ${summary.data.locations} locations shared`
            : null}
        </h3>
        {summary.isError ? <Alert tone="error">{errorMessage(summary.error)}</Alert> : null}
        <p className={`text-sm ${muted}`}>
          Names, pins, addresses, hours and phones of locations you share or have linked to
          OpenStreetMap. Never notes, kitchens, store codes, stands or anything about your
          purchases. Read it before you contribute it.
        </p>
        {summary.data && summary.data.public < summary.data.locations ? (
          <p className={`text-sm ${muted}`}>
            Link stores to OpenStreetMap or tick Share on a location to include more.
          </p>
        ) : null}
        {links("public", "the public file")}
      </section>
      <section aria-labelledby={`${titleId}-household`} className="flex flex-col gap-2 pt-4">
        <h3 id={`${titleId}-household`} className="font-medium">
          Household
        </h3>
        <p className={`text-sm ${muted}`}>
          Everything, including store codes, notes and kitchens. Keep it private.
        </p>
        {links("household", "the household file")}
      </section>
    </Dialog>
  );
}

function FindNearbyDialog({ onClose }: { onClose: () => void }) {
  const titleId = useId();
  return (
    <Dialog
      open
      onClose={onClose}
      labelledBy={titleId}
      className="max-h-[80vh] overflow-y-auto p-5"
    >
      <div className="mb-3 flex items-start justify-between gap-3">
        <h2 id={titleId} className={sectionHeading}>
          Find nearby
        </h2>
        <Button variant="ghost" onClick={onClose}>
          Close
        </Button>
      </div>
      <OsmAdoptionPanel bare />
    </Dialog>
  );
}

// --- OpenStreetMap adoption -------------------------------------------------

const RADII = [500, 1000, 2000, 5000, 10000, 20000];

export function OsmAdoptionPanel({ bare = false }: { bare?: boolean }) {
  const homeBases = useHomeBases();
  const [chosen, setChosen] = useState("");
  // Pre-set to the only kitchen when there is exactly one (UI-3.8).
  const only = homeBases.data?.length === 1 ? homeBases.data[0].id : "";
  const homeBaseId = chosen || only;
  const setHomeBaseId = setChosen;
  const [radius, setRadius] = useState(2000);
  const [searched, setSearched] = useState<{ homeBaseId: string; radius: number } | null>(null);
  const candidates = useOsmCandidates(
    searched?.homeBaseId ?? "",
    searched?.radius ?? 0,
    searched !== null,
  );
  const disabled = candidates.isError && isIntegrationDisabled(candidates.error);

  if (homeBases.data && homeBases.data.length === 0) {
    return (
      <p className={`text-sm ${muted}`}>
        Finding nearby shops starts from one of your kitchens. Add one first, under{" "}
        <Link
          to="/settings/kitchens"
          className={`${tapTarget} rounded-sm font-medium underline ${focusRing}`}
        >
          Settings → Kitchens
        </Link>
        .
      </p>
    );
  }

  const Wrapper = bare ? "div" : Card;
  return (
    <Wrapper>
      {bare ? null : <h2 className={`${sectionHeading} mb-1`}>Adopt from OpenStreetMap</h2>}
      <p className="mb-3 text-sm text-neutral-600 dark:text-neutral-400">
        Lists food shops and marketplaces near a kitchen so you can adopt the ones you use.
        Optional; needs the Overpass integration switched on. © OpenStreetMap contributors.
      </p>
      <form
        className="grid gap-3 sm:grid-cols-3"
        aria-label="Find OpenStreetMap candidates"
        onSubmit={(e) => {
          e.preventDefault();
          if (homeBaseId) setSearched({ homeBaseId, radius });
        }}
      >
        <SelectField
          id="osm-home-base"
          label="Kitchen"
          value={homeBaseId}
          onChange={(e) => setHomeBaseId(e.target.value)}
          required
        >
          <option value="">{homeBases.isPending ? "Loading…" : "Choose"}</option>
          {(homeBases.data ?? []).map((h) => (
            <option key={h.id} value={h.id}>
              {h.name}
            </option>
          ))}
        </SelectField>
        <SelectField
          id="osm-radius"
          label="Radius"
          value={String(radius)}
          onChange={(e) => setRadius(Number(e.target.value))}
        >
          {RADII.map((r) => (
            <option key={r} value={r}>
              {r >= 1000 ? `${r / 1000} km` : `${r} m`}
            </option>
          ))}
        </SelectField>
        <div className="flex items-end">
          <Button type="submit" variant="secondary" disabled={!homeBaseId || candidates.isFetching}>
            {candidates.isFetching ? "Searching…" : "Find candidates"}
          </Button>
        </div>
      </form>
      {disabled ? (
        <p role="status" className="mt-3 text-sm text-neutral-600 dark:text-neutral-400">
          OpenStreetMap adoption is off; set ENABLE_OVERPASS=true.
        </p>
      ) : candidates.isError ? (
        <Alert tone="error" className="mt-3">
          {geoErrorMessage(candidates.error)}
        </Alert>
      ) : candidates.data ? (
        candidates.data.length === 0 ? (
          <p className="mt-3 text-sm text-neutral-600 dark:text-neutral-400">
            No candidates within that radius.
          </p>
        ) : (
          <ul
            aria-label="OpenStreetMap candidates"
            className="mt-3 divide-y divide-neutral-200 dark:divide-neutral-800"
          >
            {candidates.data.map((c) => (
              <CandidateRow
                key={`${c.osm_type}-${c.osm_id}`}
                candidate={c}
                homeBaseId={searched?.homeBaseId ?? ""}
                radius={searched?.radius ?? 0}
              />
            ))}
          </ul>
        )
      ) : null}
    </Wrapper>
  );
}

function CandidateRow({
  candidate,
  homeBaseId,
  radius,
}: {
  candidate: OsmCandidate;
  homeBaseId: string;
  radius: number;
}) {
  const adopt = useAdoptOsm();
  const [kind, setKind] = useState<VendorKind>(candidate.kind_guess);
  const name = candidate.name ?? `${candidate.osm_type} ${candidate.osm_id}`;
  const adopted = candidate.already_adopted || adopt.isSuccess;
  const selectId = `osm-kind-${candidate.osm_type}-${candidate.osm_id}`;
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 py-2 text-sm">
      <div className="min-w-0">
        <p className="font-medium">{name}</p>
        <p className="text-xs text-neutral-600 dark:text-neutral-400">
          {candidate.address ?? "no address"} · {describeOpeningHours(candidate.opening_hours)}
        </p>
        {adopt.isError ? (
          <p role="alert" className="text-xs text-red-700 dark:text-red-300">
            {geoErrorMessage(adopt.error)}
          </p>
        ) : null}
      </div>
      {adopted ? (
        <Badge>adopted</Badge>
      ) : (
        <div className="flex items-end gap-2">
          <div className="flex flex-col gap-1">
            <label htmlFor={selectId} className="text-xs font-medium">
              Kind
            </label>
            <select
              id={selectId}
              value={kind}
              onChange={(e) => setKind(e.target.value as VendorKind)}
              className={`min-h-11 lg:min-h-8 rounded-md border border-neutral-300 bg-white px-2 text-sm dark:border-neutral-700 dark:bg-neutral-900 ${focusRing}`}
            >
              {VENDOR_KINDS.map((k) => (
                <option key={k} value={k}>
                  {vendorKindLabel[k]}
                </option>
              ))}
            </select>
          </div>
          <Button
            variant="secondary"
            className="min-h-11 lg:min-h-8 px-2"
            disabled={adopt.isPending}
            aria-label={`Adopt ${name}`}
            onClick={() =>
              adopt.mutate({
                osm_type: candidate.osm_type,
                osm_id: candidate.osm_id,
                home_base_id: homeBaseId,
                radius_m: radius,
                vendor_kind: kind,
              })
            }
          >
            {adopt.isPending ? "Adopting…" : "Adopt"}
          </Button>
        </div>
      )}
    </li>
  );
}
