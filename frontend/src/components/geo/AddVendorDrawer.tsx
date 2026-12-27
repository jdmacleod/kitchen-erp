import { useState, type RefObject, type SyntheticEvent } from "react";
import {
  PRICE_SCOPES,
  VENDOR_KINDS,
  geoErrorMessage,
  priceScopeLabel,
  useCreateVendor,
  vendorKindLabel,
  type PriceScope,
  type Vendor,
  type VendorCreateInput,
  type VendorKind,
} from "../../api/geo";
import { RadioGroup, TextAreaField } from "../catalog/fields";
import { type FocusOnClose } from "../Dialog";
import { Drawer } from "../Drawer";
import { Alert, Field } from "../ui";

const emptyForm = {
  name: "",
  kind: "independent" as VendorKind,
  price_scope: "location" as PriceScope,
  website: "",
  shop_url: "",
  notes: "",
};

export function AddVendorDrawer({
  onClose,
  onCreated,
  returnFocus,
}: {
  onClose: () => void;
  onCreated: (vendor: Vendor) => void;
  /** Set to "caller" by the page, which focuses the new row itself (G10). */
  returnFocus: RefObject<FocusOnClose>;
}) {
  const create = useCreateVendor();
  const [form, setForm] = useState(emptyForm);
  const [invalid, setInvalid] = useState<string | null>(null);
  const set = <K extends keyof typeof emptyForm>(key: K, value: (typeof emptyForm)[K]) =>
    setForm((f) => ({ ...f, [key]: value }));
  const dirty = JSON.stringify(form) !== JSON.stringify(emptyForm);

  const onSubmit = (event: SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!form.name.trim()) {
      setInvalid("A name is required.");
      return;
    }
    setInvalid(null);
    const input: VendorCreateInput = {
      name: form.name.trim(),
      kind: form.kind,
      price_scope: form.price_scope,
    };
    if (form.website.trim()) input.website = form.website.trim();
    if (form.shop_url.trim()) input.shop_url = form.shop_url.trim();
    if (form.notes.trim()) input.notes = form.notes.trim();
    create.mutate(input, {
      onSuccess: (vendor) => {
        onClose();
        // Focusing the new row and saying what it still needs belong to the page:
        // this drawer is unmounting, and an effect in an unmounted component
        // never runs (G10).
        onCreated(vendor);
      },
    });
  };

  return (
    <Drawer
      title="Add vendor"
      returnFocus={returnFocus}
      thing="vendor"
      dirty={dirty}
      onClose={onClose}
      formId="add-vendor"
      primaryLabel="Add vendor"
      busy={create.isPending}
      busyLabel="Adding…"
    >
      <form
        id="add-vendor"
        onSubmit={onSubmit}
        className="flex flex-col gap-4"
        aria-label="Add vendor"
        noValidate
      >
        {invalid ? <Alert tone="error">{invalid}</Alert> : null}
        {create.isError ? <Alert tone="error">{geoErrorMessage(create.error)}</Alert> : null}
        <Field
          id="new-vendor-name"
          label="Name"
          autoComplete="off"
          required
          value={form.name}
          onChange={(e) => set("name", e.target.value)}
        />
        <RadioGroup
          name="new-vendor-kind"
          legend="Kind"
          options={VENDOR_KINDS.map((k) => ({ value: k, label: vendorKindLabel[k] }))}
          value={form.kind}
          onChange={(v) => set("kind", v)}
        />
        <RadioGroup
          name="new-vendor-scope"
          legend="Price scope"
          options={PRICE_SCOPES.map((s) => ({ value: s, label: priceScopeLabel[s] }))}
          value={form.price_scope}
          onChange={(v) => set("price_scope", v)}
          hint="A chain usually charges the same everywhere; a market stall sets its own."
        />
        <Field
          id="new-vendor-website"
          label="Website"
          type="url"
          autoComplete="off"
          placeholder="https://"
          value={form.website}
          onChange={(e) => set("website", e.target.value)}
        />
        <Field
          id="new-vendor-shop-url"
          label="Online shop"
          hint="Where it sells online when that is another site, such as a storefront on a delivery service. Pages you clip there count as this store’s."
          type="url"
          autoComplete="off"
          placeholder="https://"
          value={form.shop_url}
          onChange={(e) => set("shop_url", e.target.value)}
        />
        <TextAreaField
          id="new-vendor-notes"
          label="Notes"
          value={form.notes}
          onChange={(e) => set("notes", e.target.value)}
        />
      </form>
    </Drawer>
  );
}

/** Find nearby: the OpenStreetMap adoption flow in a dialog (UI-3.8). */
/** "{n} suggestions from {tool} to review · Review" above the list (spec 10, 1F). */
