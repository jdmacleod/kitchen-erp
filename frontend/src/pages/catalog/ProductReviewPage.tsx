import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router";
import { formatPack, useProduct, useUnits } from "../../api/catalog";
import { errorMessage, isApiError } from "../../api/client";
import {
  ROLE_LABELS,
  type PhotoRole,
  type PhotoSummary,
  type ProductPhoto,
} from "../../api/productPhotos";
import {
  CHANNEL_WORDS,
  KIND_LABELS,
  SOURCE_BADGES,
  isReading,
  readingWords,
  takenBy,
  LOOKUP_OVERDUE_MINUTES,
  useAcceptProposal,
  useLookUp,
  useProductsHelper,
  usePendingProposals,
  useProposal,
  useRejectProposal,
  type AcceptInput,
  type FieldCandidate,
  type PriceBasis,
  type Pack,
  type ProductKind,
  type Proposal,
  type ProposalField,
  type ReviewCandidate,
} from "../../api/proposals";
import { Badge } from "../../components/catalog/fields";
import {
  IngredientPicker,
  ingredientIdFor,
  needsCategory,
  type IngredientChoice,
} from "../../components/catalog/IngredientPicker";
import { ProductThumb } from "../../components/catalog/ProductThumb";
import { identifiedNote, StatusNotice } from "../../components/catalog/ProposalStatusNotice";
import { whose } from "../../components/catalog/StoreBrandBadge";
import { UnitSelect } from "../../components/catalog/UnitSelect";
import { useNavigateWithNotice } from "../../components/Notice";
import { SegmentedControl } from "../../components/SegmentedControl";
import {
  Alert,
  Button,
  EmptyState,
  Field,
  PageHeader,
  focusRing,
  sectionHeading,
} from "../../components/ui";
import { formatDate, formatDateTime } from "../../lib/format";
import { usePageTitle } from "../../lib/usePageTitle";
import { piecesFit } from "./ProductForm";
import { defaultMain, PhotoSize, pixels } from "./reviewPhotos";
import { comparedPrice, fieldChanges, parsePieces, showPrice, showValue } from "./reviewValues";
import { WhatsNew } from "./WhatsNew";

export { basisText, parsePieces, showPrice, showValue } from "./reviewValues";

const muted = "text-neutral-600 dark:text-neutral-400";
const reviewHeading = `${sectionHeading} mb-2`;
const ROLE_OPTIONS = Object.entries(ROLE_LABELS) as [PhotoRole, string][];
const KIND_OPTIONS = (Object.entries(KIND_LABELS) as [ProductKind, string][]).map(
  ([value, label]) => ({ value, label }),
);
/** The fields a review shows, in order, with their labels. */
const REVIEWED: [string, string][] = [
  ["title", "Name"],
  ["brand", "Brand"],
  ["pack", "Pack"],
  ["pieces", "Pieces"],
  ["gtin", "Barcode"],
];

const DECIMAL = /^\d{1,8}(\.\d{1,4})?$/;

export function ProductReviewPage() {
  const { id } = useParams<{ id: string }>();
  const proposal = useProposal(id);
  usePageTitle("Review product");
  if (proposal.isPending) {
    return (
      <>
        <PageHeader title="Review product" />
        <p role="status" className={`text-sm ${muted}`}>
          Loading…
        </p>
      </>
    );
  }
  if (proposal.isError) {
    const missing = isApiError(proposal.error) && proposal.error.status === 404;
    return (
      <>
        <PageHeader title="Review product" />
        {missing ? (
          <EmptyState title="No such proposal">
            <Link to="/" className={`rounded-md underline ${focusRing}`}>
              Back to Home
            </Link>
          </EmptyState>
        ) : (
          <Alert tone="error">{errorMessage(proposal.error)}</Alert>
        )}
      </>
    );
  }
  return <Review key={proposal.data.id} proposal={proposal.data} />;
}

interface Choice {
  /** The index into [chosen, ...alternatives], or null while a conflict is open. */
  index: number | null;
}

/** A field's choices, the merge's first; the same value from another source is one choice. */
function candidates(field: ProposalField): FieldCandidate[] {
  const seen = new Set<string>();
  return [field, ...field.alternatives].filter((c) => {
    const key = JSON.stringify(c.value);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function Review({ proposal }: { proposal: Proposal }) {
  const fields = proposal.fields;
  const readOnly = proposal.status !== "pending";
  const reading = isReading(proposal);
  const lookAlikes = proposal.look_alikes ?? [];
  const nothingRead = !reading && Object.keys(fields).length === 0;
  const strong = proposal.match.strong ?? null;
  const strongProduct = useProduct(strong?.product_id);
  const pending = usePendingProposals();
  const navigateWithNotice = useNavigateWithNotice();
  const accept = useAcceptProposal(proposal.id);
  const reject = useRejectProposal(proposal.id);
  const id = useId();
  const matchRef = useRef<HTMLFieldSetElement>(null);

  // With nothing in the catalog to update, a new product is the only answer: preselect it.
  const nothingToUpdate =
    !proposal.match.strong &&
    (proposal.match.candidates ?? []).length === 0 &&
    proposal.kind === "new_product";
  const [match, setMatch] = useState<string | null>(
    proposal.match.preselect ?? (nothingToUpdate ? "new" : null),
  );
  const [choices, setChoices] = useState<Record<string, Choice>>(() =>
    Object.fromEntries(
      Object.entries(fields).map(([name, f]) => [name, { index: f?.conflict ? null : 0 }]),
    ),
  );
  const [typed, setTyped] = useState<Record<string, string>>({});
  // Fields the person chose or typed; only these replace what an updated product has.
  const [touched, setTouched] = useState<Set<string>>(new Set());
  const touch = (name: string) => setTouched((t) => new Set(t).add(name));
  // A new product starts with the title as a short name, unless the full one is asked for (issue 347).
  const [fullTitle, setFullTitle] = useState(false);
  const [ingredient, setIngredient] = useState<IngredientChoice | null>(null);
  const productPhotos = proposal.photos.filter((p) => p.role === "product");
  // The person's choice of main photo; until they make one, the default below applies.
  const [chosenMain, setChosenMain] = useState<string | null>(null);
  const [roles, setRoles] = useState<Record<string, PhotoRole>>({});
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const brandOrCode = Boolean(fields.brand?.value || fields.gtin?.value);
  // A store's own brand starts as a store brand (2R); the person can still change it.
  // A barcode under a store family's own prefix suggests a store brand too (2R-3); the
  // hint below the kind says so, and the person confirms or changes it.
  const byBarcode = !proposal.house_brand && (proposal.barcode_families?.length ?? 0) > 0;
  const [kind, setKind] = useState<ProductKind>(
    proposal.house_brand || byBarcode ? "private_label" : brandOrCode ? "branded" : "loose",
  );
  const vendor = proposal.vendor;
  const [recordPrice, setRecordPrice] = useState(
    Boolean(proposal.price && vendor?.suggested_location_id),
  );
  const [location, setLocation] = useState<string | null>(vendor?.suggested_location_id ?? null);
  // A page that prices per different quantities (per lb and each) must be settled by a person.
  const priceConflict = Boolean(fields.price?.conflict);
  const pagePrice: PriceBasis | null = proposal.price
    ? {
        amount: proposal.price.amount,
        qty: proposal.price.qty ?? "1",
        unit: proposal.price.unit ?? "each",
      }
    : null;
  const [priceEdit, setPriceEdit] = useState<PriceBasis | null>(priceConflict ? pagePrice : null);
  // The posted price Accept would record, as edited, or none when it records none.
  const postedPrice = recordPrice ? (priceEdit ?? pagePrice) : null;
  const priceValid =
    !priceEdit ||
    (DECIMAL.test(priceEdit.amount.trim()) &&
      DECIMAL.test(priceEdit.qty.trim()) &&
      Number(priceEdit.qty) > 0 &&
      priceEdit.unit !== "");
  const [taken, setTaken] = useState<{ product_id: string; name: string | null } | null>(null);
  const isNew = match === "new";
  const targetProduct = useProduct(
    match?.startsWith("update:") ? match.slice("update:".length) : undefined,
  );
  // The server's rule for an update's own product, so review lists what opened it (issue 588);
  // against another product the page compares by itself. A found name is never news.
  const news = proposal.product_id === targetProduct.data?.id ? proposal.whats_new : null;
  const isNews = (name: string) => (news ? news.includes(name) : name !== "title");
  /** What the product being updated already has; accepting keeps it unless the person changes it. */
  const current = (name: string): unknown => {
    const p = isNew ? undefined : targetProduct.data;
    if (!p) return undefined;
    if (name === "title") return p.name || undefined;
    if (name === "brand") return p.brand || undefined;
    if (name === "pack")
      return p.pack_qty && p.pack_unit ? { qty: p.pack_qty, unit: p.pack_unit } : undefined;
    if (name === "pieces")
      return p.pack_count
        ? { count: String(p.pack_count), ...(p.piece_name ? { name: p.piece_name } : {}) }
        : undefined;
    return undefined;
  };
  /** The main photo of the product being updated: keeping it is a choice, and the default unless a larger photo arrives. */
  const currentMain = isNew ? null : (targetProduct.data?.photo ?? null);
  const smaller = (photo: PhotoSummary) => {
    const have = pixels(currentMain);
    const offered = pixels(photo);
    return have !== null && offered !== null && offered < have;
  };
  // A choice stops applying when the match changes away from the product whose photo it was.
  const choosable =
    chosenMain !== null &&
    (chosenMain === currentMain?.id || productPhotos.some((p) => p.id === chosenMain));
  const mainPhoto = choosable ? chosenMain : defaultMain(productPhotos, currentMain);
  const kept = (name: string) => !touched.has(name) && current(name) !== undefined;
  // Keeping what the product being updated has settles a conflict: the server writes
  // nothing of it, so only a field with no kept value and no choice is still open.
  const conflicts = REVIEWED.filter(
    ([name]) => fields[name]?.conflict && choices[name]?.index === null && !kept(name),
  );
  const collapsible =
    Boolean(strong) && match === proposal.match.preselect && conflicts.length === 0 && !nothingRead;
  const [editing, setEditing] = useState(!collapsible);

  useEffect(() => {
    // Focus starts on Match (10).
    matchRef.current?.querySelector<HTMLInputElement>("input:checked, input")?.focus();
  }, []);

  const shortTitle =
    isNew && proposal.short_title && !fullTitle && !touched.has("title")
      ? proposal.short_title
      : null;
  const chosenValue = (name: string): unknown => {
    if (typed[name] !== undefined) return typed[name];
    if (name === "title" && shortTitle) return shortTitle;
    if (kept(name)) return current(name);
    const field = fields[name];
    const index = choices[name]?.index;
    if (!field || index === null || index === undefined) return undefined;
    return candidates(field)[index]?.value;
  };
  const title = String(chosenValue("title") ?? "").trim();
  // Pieces go with a pack sold by weight or volume ("12 oz in 4 links"); a pack
  // counted in each already says how many, so the box is not offered for one.
  const units = useUnits();
  const packUnit = ((): string => {
    const pack = chosenValue("pack");
    if (typeof pack === "string")
      return /^\d+(?:\.\d+)?\s*([a-zA-Z_ ]+)$/.exec(pack.trim())?.[1].trim().toLowerCase() ?? "";
    return (pack as Pack | undefined)?.unit ?? "";
  })();
  const piecesOffered = !units.data || piecesFit(packUnit, units.data);
  // A new ingredient for a pack sold by volume starts in ml (issue 358).
  const packByVolume =
    units.data?.find((u) => u.code === packUnit || u.aliases.includes(packUnit))?.dimension ===
    "volume";

  // A new product the sameness rules call one the catalog has asks once (issue 348).
  const [confirmedNew, setConfirmedNew] = useState(false);
  const sameAs =
    isNew && !confirmedNew ? proposal.candidates?.find((c) => c.verdict === "same") : undefined;
  const blocker = ((): string | null => {
    if (readOnly) return null;
    if (!match) return "Choose whether to update a product or create one";
    if (conflicts.length > 0) return `Choose a ${conflicts[0][1].toLowerCase()} to accept`;
    if (sameAs) return `This looks like ${sameAs.name}, already in your catalog`;
    if (isNew && !ingredient) return "Choose an ingredient to accept";
    if (isNew && needsCategory(ingredient)) return "Choose a category for the new ingredient";
    if (isNew && !title) return "Give the product a name to accept";
    if (recordPrice && !location) return "Choose the store for the posted price";
    if (recordPrice && !priceValid) return "Give the posted price an amount and what it is for";
    return null;
  })();

  const edits = (): Record<string, unknown> => {
    const out: Record<string, unknown> = {};
    for (const [name, field] of Object.entries(fields)) {
      if (!field || typed[name] !== undefined || kept(name)) continue;
      if (name === "pieces" && !piecesOffered) continue;
      const index = choices[name]?.index;
      // A choice other than the merge's, one that settles a conflict, or one made over
      // what the product has, is the person's.
      if (
        index !== null &&
        index !== undefined &&
        (index !== 0 || field.conflict || touched.has(name))
      )
        out[name] = candidates(field)[index].value;
    }
    if (shortTitle && !("title" in typed)) out.title = shortTitle;
    for (const [name, value] of Object.entries(typed)) {
      if (name === "pack") {
        const m = /^(\d+(?:\.\d+)?)\s*([a-zA-Z_ ]+)$/.exec(value.trim());
        if (m) out.pack = { qty: m[1], unit: m[2].trim().toLowerCase() };
      } else if (name === "pieces") {
        if (!piecesOffered) continue;
        const pieces = parsePieces(value);
        if (pieces) out.pieces = pieces;
      } else if (value.trim() !== "") out[name] = value.trim();
    }
    return out;
  };

  const goNext = async (notice: { message: string; productId?: string }) => {
    const refreshed = await pending.refetch();
    const next = refreshed.data?.items.find((p) => p.id !== proposal.id);
    const action = notice.productId
      ? { label: "Open it", to: `/catalog/products/${notice.productId}` }
      : undefined;
    if (next)
      navigateWithNotice(`/catalog/products/review/${next.id}`, {
        tone: "success",
        message: notice.message,
        action,
      });
    else if (notice.productId)
      navigateWithNotice(`/catalog/products/${notice.productId}`, {
        tone: "success",
        message: notice.message,
      });
    else navigateWithNotice("/", { tone: "success", message: notice.message });
  };

  // "Later" decides nothing: it opens the next proposal and leaves this one in the
  // queue, so one update nobody is sure about cannot hold up the rest (issue 593).
  // The
  // queue opens the oldest, and until now only Accept or Reject moved on.
  const others = (pending.data?.items ?? []).filter((p) => p.id !== proposal.id);
  const goLater = async () => {
    const refreshed = await pending.refetch();
    const next = (refreshed.data?.items ?? []).find((p) => p.id !== proposal.id);
    if (next)
      // Explicitly ignored rather than left floating: the three in goNext above
      // are a counted suppression, and a fourth would grow that baseline.
      void navigateWithNotice(`/catalog/products/review/${next.id}`, {
        tone: "info",
        message: "Left for later. It stays in the queue.",
      });
  };

  const doAccept = async (target: string | null = match) => {
    if (!target) return;
    setTaken(null);
    const input: AcceptInput = {
      action: target === "new" ? "new" : "update",
      product_id: target.startsWith("update:") ? target.slice("update:".length) : undefined,
      edits: edits(),
      main_photo_id: mainPhoto ?? undefined,
      photo_roles: roles,
      hidden_photo_ids: [...hidden],
      record_price: recordPrice,
      price:
        recordPrice && priceEdit
          ? { amount: priceEdit.amount.trim(), qty: priceEdit.qty.trim(), unit: priceEdit.unit }
          : undefined,
      vendor_location_id: recordPrice ? (location ?? undefined) : undefined,
    };
    if (target === "new") {
      input.kind = kind;
      input.ingredient_id = ingredient
        ? await ingredientIdFor(ingredient, packByVolume ? "ml" : undefined)
        : undefined;
    }
    accept.mutate(input, {
      onSuccess: (done) => {
        const name = title || "the product";
        void goNext({
          message: `${input.action === "new" ? "Added" : "Updated"} ${name}.${identifiedNote(done)}`,
          productId: done.result?.product_id,
        });
      },
      onError: (e) => setTaken(takenBy(e)),
    });
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (
      e.key === "Enter" &&
      (e.metaKey || e.ctrlKey) &&
      !blocker &&
      !readOnly &&
      !accept.isPending
    ) {
      e.preventDefault();
      void doAccept();
    }
  };

  const heading = match?.startsWith("update:")
    ? `Update ${matchName(match, proposal, strongProduct.data?.name)}`
    : title
      ? `New product: ${title}`
      : "New product";
  const how = proposal.capture ? CHANNEL_WORDS[proposal.capture.channel] : "from the lookup helper";
  const when = proposal.capture?.captured_at ?? proposal.created_at;
  const evidence =
    productPhotos.find((p) => p.id === mainPhoto) ?? productPhotos[0] ?? proposal.photos[0];

  return (
    <div onKeyDown={onKeyDown} className="pb-24 lg:pb-0">
      <PageHeader
        title={heading}
        description={[
          vendor ? `From ${vendor.name}` : null,
          how[0].toUpperCase() + how.slice(1),
          formatDate(when),
        ]
          .filter(Boolean)
          .join(" · ")}
      />
      <StatusNotice proposal={proposal} />
      <div className="flex flex-col gap-8 lg:grid lg:grid-cols-[20rem_1fr] lg:items-start">
        <aside aria-label="Evidence" className="flex flex-col gap-2 lg:sticky lg:top-4">
          {evidence ? (
            <EvidencePhoto photo={evidence} />
          ) : (
            <div
              className={`flex h-30 items-center justify-center rounded-md bg-neutral-100 text-sm dark:bg-neutral-800 ${muted}`}
            >
              {currentMain ? "No new photo" : "No photo"}
            </div>
          )}
          {proposal.capture?.source_url ? (
            <p className={`text-sm break-all ${muted}`}>{proposal.capture.source_url}</p>
          ) : null}
          <p className={`text-sm ${muted}`}>
            {how[0].toUpperCase() + how.slice(1)} ·{" "}
            <time dateTime={when}>{formatDateTime(when)}</time>
          </p>
          {readingWords(proposal.reading) ? (
            <p className={`text-sm ${muted}`}>{readingWords(proposal.reading)}</p>
          ) : null}
          {readOnly ? null : <LookUp proposal={proposal} />}
        </aside>

        <div className="flex min-w-0 flex-col gap-8">
          {reading && Object.keys(fields).length === 0 ? (
            <div role="status" className="flex flex-col gap-2">
              <p className={`text-sm ${muted}`}>
                {proposal.capture?.channel === "photo"
                  ? "Reading this photo…"
                  : "Reading this page…"}
              </p>
              {[0, 1, 2].map((i) => (
                <div
                  key={i}
                  className="h-5 w-2/3 animate-pulse rounded-sm bg-neutral-200 dark:bg-neutral-800"
                />
              ))}
            </div>
          ) : null}
          {nothingRead && !readOnly ? (
            <Alert tone="info">Nothing could be read from this photo. Fill in what you know.</Alert>
          ) : null}

          <fieldset ref={matchRef} disabled={readOnly}>
            <legend className={reviewHeading}>Match</legend>
            <div className="flex flex-col gap-1">
              {matchOptions(proposal, strongProduct.data?.name).map((o) => (
                <RadioRow
                  key={o.value}
                  name={`${id}-match`}
                  checked={match === o.value}
                  onChange={() => setMatch(o.value)}
                >
                  <span className="flex min-w-0 items-center gap-3">
                    {o.candidate ? (
                      <ProductThumb
                        name={o.candidate.name}
                        photo={o.candidate.photo}
                        categoryKey={o.candidate.ingredient.category_key}
                      />
                    ) : null}
                    <span className="flex min-w-0 flex-col">
                      <span>
                        {o.label}
                        {o.pack ? (
                          <>
                            {" "}
                            <span className={muted}>· {o.pack}</span>
                          </>
                        ) : null}
                      </span>
                      {/* The space keeps the note a separate phrase in the radio's name. */}
                      {o.note ? (
                        <>
                          {" "}
                          <span className={`text-xs ${muted}`}>{o.note}</span>
                        </>
                      ) : null}
                    </span>
                  </span>
                </RadioRow>
              ))}
            </div>
            {lookAlikes.length > 0 && !readOnly ? (
              <p data-testid="look-alikes" className={`mt-2 px-3 text-sm ${muted}`}>
                Also waiting: {lookAlikes.length} likely the same.{" "}
                {lookAlikes.map((a, i) => (
                  <span key={a.id}>
                    {i > 0 ? ", " : null}
                    <Link
                      to={`/catalog/products/review/${a.id}`}
                      className={`underline ${focusRing}`}
                    >
                      {a.title ?? "Untitled"}
                    </Link>
                  </span>
                ))}
              </p>
            ) : null}
          </fieldset>

          {match?.startsWith("update:") && targetProduct.data && !reading ? (
            <WhatsNew
              changes={fieldChanges(
                // What Accept would write: the person's choice, else what was found.
                REVIEWED.filter(([name]) => touched.has(name) || name in typed || isNews(name)).map(
                  ([name]) => {
                    const chosen = touched.has(name) || name in typed;
                    return [name, chosen ? chosenValue(name) : fields[name]?.value, chosen];
                  },
                ),
                (name) =>
                  name === "gtin" ? (targetProduct.data.barcode ?? undefined) : current(name),
              )}
              labels={Object.fromEntries(REVIEWED)}
              headingClass={reviewHeading}
              photos={productPhotos.length}
              price={postedPrice && vendor ? `${showPrice(postedPrice)} at ${vendor.name}` : null}
            />
          ) : null}

          <section aria-labelledby={`${id}-summary`}>
            <h2 id={`${id}-summary`} className={reviewHeading}>
              Summary
            </h2>
            <p data-testid="review-summary" className="text-sm">
              {REVIEWED.filter(
                ([name]) =>
                  name !== "pieces" || (piecesOffered && chosenValue("pieces") !== undefined),
              )
                .map(([name]) => showValue(name, chosenValue(name)))
                .join(" · ")}
            </p>
            {taken ? (
              <TakenPanel
                code={showValue("gtin", chosenValue("gtin"))}
                taken={taken}
                onUpdateInstead={(pid) => {
                  setMatch(`update:${pid}`);
                  void doAccept(`update:${pid}`);
                }}
                onKeepReviewing={() => setTaken(null)}
              />
            ) : null}
            {!editing && !readOnly ? (
              <Button variant="secondary" className="mt-2" onClick={() => setEditing(true)}>
                Edit details
              </Button>
            ) : null}
            {editing ? (
              <div className="mt-3 flex flex-col gap-4">
                {shortTitle ? (
                  <ShortTitleNote
                    full={fields.title ? showValue("title", fields.title.value) : ""}
                    onFull={() => setFullTitle(true)}
                  />
                ) : null}
                {REVIEWED.map(([name, label]) => {
                  if (name === "pieces" && !piecesOffered) return null;
                  const field = fields[name];
                  if (field && (field.alternatives.length > 0 || field.conflict)) {
                    return (
                      <Alternatives
                        key={name}
                        name={name}
                        label={label}
                        field={field}
                        index={kept(name) ? null : (choices[name]?.index ?? null)}
                        keep={
                          current(name) !== undefined ? showValue(name, current(name)) : undefined
                        }
                        keeping={kept(name)}
                        onKeep={() => {
                          setTouched((t) => {
                            const next = new Set(t);
                            next.delete(name);
                            return next;
                          });
                        }}
                        disabled={readOnly}
                        onChoose={(index) => {
                          touch(name);
                          setChoices({ ...choices, [name]: { index } });
                          const rest = { ...typed };
                          delete rest[name];
                          setTyped(rest);
                        }}
                      />
                    );
                  }
                  return (
                    <div key={name}>
                      <Field
                        id={`${id}-${name}`}
                        label={label}
                        disabled={readOnly}
                        value={
                          typed[name] ??
                          (kept(name) || field
                            ? showValue(name, kept(name) ? current(name) : field?.value).replace(
                                /^—$/,
                                "",
                              )
                            : "")
                        }
                        onChange={(e) => {
                          touch(name);
                          setTyped({ ...typed, [name]: e.target.value });
                        }}
                        hint={
                          field && kept(name)
                            ? `Kept from the product. ${field.via === "helper" ? "The lookup helper" : "The page"} says “${showValue(name, field.value)}”; type here to change it.`
                            : field
                              ? `${field.via === "helper" ? "Lookup helper" : SOURCE_BADGES[field.source]}${field.source === "model" ? " · a guess" : ""}`
                              : undefined
                        }
                      />
                    </div>
                  );
                })}
              </div>
            ) : null}
          </section>

          {isNew ? (
            <section aria-labelledby={`${id}-ingredient`}>
              <h2 id={`${id}-ingredient`} className={reviewHeading}>
                Ingredient
              </h2>
              <IngredientPicker
                id={`${id}-ingredient-picker`}
                value={ingredient}
                onChange={setIngredient}
                suggestFrom={title}
                disabled={readOnly}
                proposalId={proposal.id}
              />
            </section>
          ) : null}

          {proposal.photos.length > 0 ? (
            <fieldset disabled={readOnly}>
              <legend className={reviewHeading}>Images</legend>
              <ul className="grid grid-cols-2 gap-4 sm:grid-cols-3">
                {currentMain ? (
                  <CurrentMainTile
                    photo={currentMain}
                    name={`${id}-main`}
                    main={mainPhoto === currentMain.id}
                    onMain={() => setChosenMain(currentMain.id)}
                  />
                ) : null}
                {proposal.photos.map((photo) => (
                  <ReviewTile
                    key={photo.id}
                    photo={photo}
                    name={`${id}-main`}
                    role={roles[photo.id] ?? photo.role}
                    main={mainPhoto === photo.id}
                    smaller={smaller(photo)}
                    hidden={hidden.has(photo.id)}
                    onMain={() => setChosenMain(photo.id)}
                    onRole={(role) => setRoles({ ...roles, [photo.id]: role })}
                    onHidden={(h) => {
                      const next = new Set(hidden);
                      if (h) next.add(photo.id);
                      else next.delete(photo.id);
                      setHidden(next);
                    }}
                  />
                ))}
              </ul>
            </fieldset>
          ) : null}

          {isNew ? (
            <section aria-labelledby={`${id}-kind`}>
              <h2 id={`${id}-kind`} className={reviewHeading}>
                Kind
              </h2>
              <SegmentedControl
                label="Kind"
                options={KIND_OPTIONS}
                value={kind}
                onChange={setKind}
              />
              {byBarcode ? (
                <p
                  className="mt-1 text-xs text-neutral-600 dark:text-neutral-400"
                  data-testid="barcode-family-hint"
                >
                  The barcode starts with{" "}
                  {proposal.barcode_families!.map((f) => whose(f.name)).join(" or ")} own-brand
                  prefix. Check the package.
                </p>
              ) : null}
            </section>
          ) : null}

          {proposal.price ? (
            <section aria-labelledby={`${id}-price`}>
              <h2 id={`${id}-price`} className={reviewHeading}>
                Price
              </h2>
              <p className="text-sm">
                Posted at {showPrice(proposal.price)}
                {proposal.price.is_promo ? " on sale" : ""}. Posted prices are kept, but not counted
                in cheapest.
              </p>
              {priceConflict ? (
                <p className="mt-2 rounded-md border border-amber-400 px-3 py-2 text-sm text-amber-900 dark:border-amber-600 dark:text-amber-200">
                  The page gives more than one price:{" "}
                  {candidates(fields.price!)
                    .map((c) => comparedPrice(c.value))
                    .join(" and ")}
                  . Say what the posted price is for.
                </p>
              ) : null}
              {priceEdit ? (
                <fieldset
                  className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-3"
                  disabled={readOnly}
                >
                  <legend className="sr-only">Posted price</legend>
                  <Field
                    id={`${id}-price-amount`}
                    label="Posted price"
                    inputMode="decimal"
                    autoComplete="off"
                    value={priceEdit.amount}
                    onChange={(e) => setPriceEdit({ ...priceEdit, amount: e.target.value })}
                  />
                  <Field
                    id={`${id}-price-qty`}
                    label="For"
                    inputMode="decimal"
                    autoComplete="off"
                    value={priceEdit.qty}
                    onChange={(e) => setPriceEdit({ ...priceEdit, qty: e.target.value })}
                  />
                  <UnitSelect
                    id={`${id}-price-unit`}
                    label="Unit"
                    value={priceEdit.unit}
                    onChange={(unit) => setPriceEdit({ ...priceEdit, unit })}
                  />
                </fieldset>
              ) : !readOnly && pagePrice ? (
                <button
                  type="button"
                  onClick={() => setPriceEdit(pagePrice)}
                  className={`mt-1 inline-flex min-h-11 items-center text-sm text-blue-700 underline lg:min-h-9 dark:text-blue-300 ${focusRing}`}
                >
                  Change the price or what it is for
                </button>
              ) : null}
              {vendor && vendor.locations.length > 0 ? (
                <div className="mt-2 flex flex-col gap-2">
                  <label className="inline-flex min-h-11 items-center gap-2 text-sm lg:min-h-9">
                    <input
                      type="checkbox"
                      checked={recordPrice}
                      disabled={readOnly}
                      onChange={(e) => setRecordPrice(e.target.checked)}
                      className={`size-4 ${focusRing}`}
                    />
                    Record this posted price
                  </label>
                  {recordPrice ? (
                    <label className="flex flex-col gap-1 text-sm">
                      At which {vendor.name} store?
                      <select
                        value={location ?? ""}
                        disabled={readOnly}
                        onChange={(e) => setLocation(e.target.value || null)}
                        className={`min-h-11 rounded-md border border-neutral-300 bg-white px-2 lg:min-h-9 dark:border-neutral-700 dark:bg-neutral-900 ${focusRing}`}
                      >
                        <option value="">Choose a store</option>
                        {vendor.locations.map((l) => (
                          <option key={l.id} value={l.id}>
                            {l.name}
                          </option>
                        ))}
                      </select>
                    </label>
                  ) : null}
                </div>
              ) : (
                <p className="mt-2 rounded-md border border-amber-400 px-3 py-2 text-sm text-amber-900 dark:border-amber-600 dark:text-amber-200">
                  {vendor ? (
                    <>
                      {vendor.name} has no stores yet, so no price is recorded.{" "}
                      <Link
                        to={`/catalog/vendors/${vendor.id}`}
                        className={`rounded-sm font-medium underline ${focusRing}`}
                      >
                        Add one
                      </Link>
                    </>
                  ) : (
                    "Not one of your stores, so no price is recorded."
                  )}
                </p>
              )}
            </section>
          ) : null}

          {accept.isError && !taken ? (
            <Alert tone="error">{errorMessage(accept.error)}</Alert>
          ) : null}
          {/* A task screen below lg has no tab bar, so it offers its own way out (10, PD17). */}
          <Link
            to="/"
            className={`inline-flex min-h-11 items-center self-start text-sm underline lg:hidden ${focusRing}`}
          >
            Cancel
          </Link>
          {reject.isError ? <Alert tone="error">{errorMessage(reject.error)}</Alert> : null}

          {readOnly ? null : (
            <div className="fixed inset-x-0 bottom-0 z-10 flex flex-wrap items-center gap-3 border-t border-neutral-200 bg-white px-4 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] lg:sticky lg:bottom-4 lg:inset-x-auto lg:flex-nowrap lg:rounded-lg lg:border lg:pb-3 dark:border-neutral-800 dark:bg-neutral-900">
              {blocker ? (
                <span className={`basis-full text-sm lg:min-w-0 lg:flex-1 lg:basis-auto ${muted}`}>
                  {blocker}
                  {sameAs ? (
                    <Button
                      variant="ghost"
                      className="min-h-11 lg:min-h-8 px-2"
                      onClick={() => setConfirmedNew(true)}
                    >
                      It's a new product
                    </Button>
                  ) : null}
                </span>
              ) : (
                <span className={`hidden text-xs lg:inline lg:flex-1 ${muted}`}>
                  Ctrl or ⌘ + Enter accepts
                </span>
              )}
              <Button
                variant="ghost"
                className="min-h-14 flex-1 lg:min-h-10 lg:flex-none"
                disabled={others.length === 0 || reject.isPending || accept.isPending}
                onClick={() => void goLater()}
              >
                Later
              </Button>
              <Button
                variant="secondary"
                className="min-h-14 flex-1 lg:min-h-10 lg:flex-none"
                disabled={reject.isPending || accept.isPending}
                onClick={() =>
                  reject.mutate(undefined, {
                    onSuccess: () => void goNext({ message: "Rejected. The capture is kept." }),
                  })
                }
              >
                Reject
              </Button>
              <Button
                className="min-h-14 flex-1 lg:min-h-10 lg:flex-none"
                disabled={Boolean(blocker) || accept.isPending}
                onClick={() => void doAccept()}
              >
                {accept.isPending ? "Accepting…" : "Accept"}
              </Button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function matchName(match: string, proposal: Proposal, strongName: string | undefined): string {
  const pid = match.slice("update:".length);
  if (proposal.match.strong?.product_id === pid && strongName) return strongName;
  return proposal.match.candidates?.find((c) => c.product_id === pid)?.name ?? "product";
}

const STRONG_NOTES: Record<NonNullable<Proposal["match"]["strong"]>["reason"], string> = {
  identifier: "Same barcode",
  listing: "Same store page",
  lookup: "Looked up for this product",
};

/** What a candidate's verdict says beside it (2P). A note informs; it never preselects. */
export function verdictNote(c: ReviewCandidate): string {
  switch (c.verdict) {
    case "same":
      return "Likely the same product";
    case "other_size": {
      const pack = formatPack(c.pack_qty, c.pack_unit);
      return pack ? `Different size (${pack})` : "Different size";
    }
    case "variant": {
      if (c.reasons.includes("gtin")) return "Different variant (another barcode)";
      const theirs = c.only_there.join(" ");
      const mine = c.only_here.join(" ");
      const words = theirs && mine ? `${theirs}, not ${mine}` : theirs || `not ${mine}`;
      return `Different variant (${words})`;
    }
    default:
      return c.reasons.includes("brand") ? "Same name, another brand" : "Similar name";
  }
}

interface MatchOption {
  value: string;
  label: string;
  note?: string;
  pack?: string;
  candidate?: ReviewCandidate;
}

function matchOptions(proposal: Proposal, strongName: string | undefined): MatchOption[] {
  const out: MatchOption[] = [];
  const strong = proposal.match.strong;
  if (strong)
    out.push({
      value: `update:${strong.product_id}`,
      label: `Update ${strongName ?? "the matching product"}`,
      note: STRONG_NOTES[strong.reason],
    });
  const label = (c: { name: string; brand: string | null }) =>
    `Update ${c.name}${c.brand ? ` (${c.brand})` : ""}`;
  if (proposal.candidates) {
    for (const c of proposal.candidates) {
      if (c.product_id === strong?.product_id) continue;
      const pack = formatPack(c.pack_qty, c.pack_unit, c.pack_count, c.piece_name);
      out.push({
        value: `update:${c.product_id}`,
        label: label(c),
        note: [verdictNote(c), c.brand_note].filter(Boolean).join(" · "),
        pack: pack || undefined,
        candidate: c,
      });
    }
  } else {
    for (const c of proposal.match.candidates ?? []) {
      if (c.product_id === strong?.product_id) continue;
      out.push({ value: `update:${c.product_id}`, label: label(c), note: "Similar name" });
    }
  }
  out.push({ value: "new", label: "Create new product" });
  return out;
}

function RadioRow({
  name,
  checked,
  onChange,
  children,
  outline,
}: {
  name: string;
  checked: boolean;
  onChange: () => void;
  children: ReactNode;
  outline?: boolean;
}) {
  return (
    <label
      className={`flex min-h-11 cursor-pointer items-center gap-3 rounded-md px-3 py-2 text-sm hover:bg-neutral-50 lg:min-h-10 dark:hover:bg-neutral-800 ${
        outline ? "border border-amber-400 dark:border-amber-600" : ""
      } ${checked ? "bg-neutral-100 dark:bg-neutral-800" : ""}`}
    >
      <input
        type="radio"
        name={name}
        checked={checked}
        onChange={onChange}
        className={`size-4 ${focusRing}`}
      />
      <span className="min-w-0">{children}</span>
    </label>
  );
}

function Alternatives({
  name,
  label,
  field,
  index,
  keep,
  keeping,
  onKeep,
  disabled,
  onChoose,
}: {
  name: string;
  label: string;
  field: ProposalField;
  index: number | null;
  /** What the product being updated has, offered first. */
  keep?: string;
  keeping?: boolean;
  onKeep?: () => void;
  disabled: boolean;
  onChoose: (index: number) => void;
}) {
  const id = useId();
  return (
    <fieldset
      disabled={disabled}
      className={
        field.conflict ? "rounded-md border border-amber-400 p-3 dark:border-amber-600" : ""
      }
    >
      <legend className="text-sm font-medium">{label}</legend>
      {field.conflict ? (
        <p className="mb-1 text-sm text-amber-900 dark:text-amber-200">
          These disagree. Choose one.
        </p>
      ) : null}
      <div className="flex flex-col gap-1">
        {keep !== undefined ? (
          <RadioRow name={`${id}-${name}`} checked={Boolean(keeping)} onChange={() => onKeep?.()}>
            <span className="mr-2">Keep “{keep}”</span>
            <Badge>The product</Badge>
          </RadioRow>
        ) : null}
        {candidates(field).map((c, i) => (
          <RadioRow
            key={`${name}-${i}`}
            name={`${id}-${name}`}
            checked={index === i}
            onChange={() => onChoose(i)}
            outline={c.source === "model"}
          >
            <span className="mr-2">{showValue(name, c.value)}</span>
            <Badge>{c.via === "helper" ? "Lookup helper" : SOURCE_BADGES[c.source]}</Badge>
          </RadioRow>
        ))}
      </div>
    </fieldset>
  );
}

function TakenPanel({
  code,
  taken,
  onUpdateInstead,
  onKeepReviewing,
}: {
  code: string;
  taken: { product_id: string; name: string | null };
  onUpdateInstead: (id: string) => void;
  onKeepReviewing: () => void;
}) {
  const name = taken.name ?? "another product";
  return (
    <div
      role="alert"
      className="mt-2 flex flex-col gap-2 rounded-md border border-amber-400 px-3 py-2 text-sm text-amber-900 dark:border-amber-600 dark:text-amber-200"
    >
      <p>
        Barcode {code} already belongs to{" "}
        <Link
          to={`/catalog/products/${taken.product_id}`}
          className={`rounded-sm font-medium underline ${focusRing}`}
        >
          {name}
        </Link>
        .
      </p>
      <span className="flex flex-wrap gap-2">
        <Button variant="secondary" onClick={() => onUpdateInstead(taken.product_id)}>
          Update {name} instead
        </Button>
        <Button variant="secondary" onClick={onKeepReviewing}>
          Keep reviewing
        </Button>
      </span>
    </div>
  );
}

function EvidencePhoto({ photo }: { photo: ProductPhoto }) {
  if (!photo.urls) {
    return (
      <div
        role="status"
        className={`flex aspect-square w-full items-center justify-center rounded-md bg-neutral-100 text-sm dark:bg-neutral-800 ${muted}`}
      >
        {photo.status === "failed" ? "Couldn't process this photo" : "Preparing photo…"}
      </div>
    );
  }
  const src =
    photo.has_cutout && photo.urls.cutout_medium ? photo.urls.cutout_medium : photo.urls.medium;
  return (
    <img
      src={src}
      alt="The captured product"
      className={`aspect-square w-full max-lg:max-h-30 ${photo.has_cutout ? "object-contain cutout-shadow" : "rounded-md bg-neutral-100 object-contain dark:bg-neutral-800"}`}
    />
  );
}

/** The main photo the product has now; choosing it keeps it over the photos that arrived. */
function CurrentMainTile({
  photo,
  name,
  main,
  onMain,
}: {
  photo: PhotoSummary;
  name: string;
  main: boolean;
  onMain: () => void;
}) {
  return (
    <li
      data-testid="review-tile"
      className={`flex flex-col gap-2 rounded-md p-1 ${main ? "border-2 border-neutral-500 dark:border-neutral-400" : "border-2 border-transparent"}`}
    >
      {photo.urls ? (
        <img
          src={photo.urls.small}
          alt="The product's current main photo"
          className="aspect-square w-full rounded-md bg-neutral-100 object-cover dark:bg-neutral-800"
        />
      ) : null}
      <span className="flex flex-wrap items-center gap-2">
        <Badge>Current</Badge>
        <PhotoSize photo={photo} />
      </span>
      <label className="inline-flex min-h-11 items-center gap-2 text-sm lg:min-h-9">
        <input
          type="radio"
          name={name}
          checked={main}
          onChange={onMain}
          className={`size-4 ${focusRing}`}
        />
        {main ? "Main photo" : "Keep as main photo"}
      </label>
    </li>
  );
}

function ReviewTile({
  photo,
  name,
  role,
  main,
  smaller,
  hidden,
  onMain,
  onRole,
  onHidden,
}: {
  photo: ProductPhoto;
  name: string;
  role: PhotoRole;
  main: boolean;
  /** Fewer pixels than the product's current main photo. */
  smaller: boolean;
  hidden: boolean;
  onMain: () => void;
  onRole: (role: PhotoRole) => void;
  onHidden: (hidden: boolean) => void;
}) {
  const id = useId();
  const picture = photo.urls ? (
    <img
      src={photo.urls.small}
      alt={`${ROLE_LABELS[role]} photo`}
      className={`aspect-square w-full rounded-md bg-neutral-100 object-cover dark:bg-neutral-800 ${hidden ? "opacity-50" : ""}`}
    />
  ) : (
    <span
      role="status"
      className={`flex aspect-square w-full items-center justify-center rounded-md bg-neutral-100 p-2 text-center text-sm dark:bg-neutral-800 ${muted}`}
    >
      {photo.status === "failed" ? "Couldn't process this photo" : "Preparing photo…"}
    </span>
  );
  return (
    <li
      data-testid="review-tile"
      className={`flex flex-col gap-2 rounded-md p-1 ${main ? "border-2 border-neutral-500 dark:border-neutral-400" : "border-2 border-transparent"}`}
    >
      {picture}
      <span className="flex flex-wrap items-center gap-2">
        <PhotoSize photo={photo} />
        {smaller && role === "product" ? (
          <Badge tone="warn">Smaller than the current main photo</Badge>
        ) : null}
      </span>
      {role === "product" ? (
        <label className="inline-flex min-h-11 items-center gap-2 text-sm lg:min-h-9">
          <input
            type="radio"
            name={name}
            checked={main}
            onChange={onMain}
            className={`size-4 ${focusRing}`}
          />
          {main ? "Main photo" : "Use as main photo"}
        </label>
      ) : null}
      <label className="sr-only" htmlFor={`${id}-role`}>
        What this photo shows
      </label>
      <select
        id={`${id}-role`}
        value={role}
        onChange={(e) => onRole(e.target.value as PhotoRole)}
        className={`min-h-11 rounded-md border border-neutral-300 bg-white px-2 text-sm lg:min-h-9 dark:border-neutral-700 dark:bg-neutral-900 ${focusRing}`}
      >
        {ROLE_OPTIONS.map(([value, label]) => (
          <option key={value} value={value}>
            {label}
          </option>
        ))}
      </select>
      <label className="inline-flex min-h-11 items-center gap-2 text-sm lg:min-h-9">
        <input
          type="checkbox"
          checked={hidden}
          onChange={(e) => onHidden(e.target.checked)}
          className={`size-4 ${focusRing}`}
        />
        Hide
      </label>
    </li>
  );
}

/**
 * "Look this up online" (2N; PD8, UI-6.13): absent without a products helper;
 * then the asked, overdue and answered states.
 */
function LookUp({ proposal }: { proposal: Proposal }) {
  const helper = useProductsHelper();
  const ask = useLookUp(proposal.id);
  // A clock for "n min ago", held in state so rendering stays pure.
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const tick = window.setInterval(() => setNow(Date.now()), 30_000);
    return () => window.clearInterval(tick);
  }, []);
  if (!helper.data?.configured) return null;
  const lookup = proposal.lookup;
  if (!lookup) {
    return (
      <span className="flex flex-col gap-1">
        <Button
          variant="secondary"
          className="self-start"
          disabled={ask.isPending}
          onClick={() => ask.mutate()}
        >
          {ask.isPending ? "Asking…" : "Look this up online"}
        </Button>
        {ask.isError ? (
          <span className="text-sm text-red-800 dark:text-red-300">{errorMessage(ask.error)}</span>
        ) : null}
      </span>
    );
  }
  if (lookup.status !== "open") {
    return (
      <p className={`text-sm ${muted}`}>
        The lookup helper answered
        {lookup.answered_at ? ` ${minutesAgo(lookup.answered_at, now)}` : ""}.
      </p>
    );
  }
  const waited = (now - new Date(lookup.created_at).getTime()) / 60_000;
  if (waited > LOOKUP_OVERDUE_MINUTES) {
    return (
      <p className="rounded-md border border-amber-400 px-3 py-2 text-sm text-amber-900 dark:border-amber-600 dark:text-amber-200">
        No answer yet ·{" "}
        <Link to="/settings/system" className={`rounded-sm font-medium underline ${focusRing}`}>
          Check System
        </Link>
      </p>
    );
  }
  return (
    <p className={`text-sm ${muted}`}>
      Asked the lookup helper {minutesAgo(lookup.created_at, now)}.
    </p>
  );
}

function minutesAgo(iso: string, now: number): string {
  const minutes = Math.max(0, Math.round((now - new Date(iso).getTime()) / 60_000));
  if (minutes < 1) return "just now";
  return minutes === 1 ? "1 min ago" : `${minutes} min ago`;
}

/** "Shortened from the page title “…”" with a way back to it (issue 347). */
function ShortTitleNote({ full, onFull }: { full: string; onFull: () => void }) {
  return (
    <p className={`flex flex-wrap items-center gap-2 text-sm ${muted}`} data-testid="short-title">
      <span>
        Name shortened from the page title <span className="italic">“{full}”</span>: the brand and
        pack have fields of their own.
      </span>
      <Button variant="ghost" className="min-h-11 lg:min-h-8 px-2" onClick={onFull}>
        Use the full title
      </Button>
    </p>
  );
}
