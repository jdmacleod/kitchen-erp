import { VENDOR_KINDS, vendorKindLabel, type VendorKind } from "../../api/geo";
import type { StoreProposal } from "../../api/storeProposals";
import { isBranch, locationName, sourceOf, type NewStoreValues } from "../../lib/newStoreForm";
import { RadioGroup, SelectField } from "../catalog/fields";
import { Field } from "../ui";

const DETAILS = [
  { name: "address", label: "Address", hint: undefined },
  { name: "phone", label: "Phone", hint: undefined },
  {
    name: "store_number",
    label: "Store number",
    hint: "Later receipts that print it go to this store.",
  },
  { name: "opening_hours", label: "Opening hours", hint: "Like Mo-Sa 08:00-21:00. Blank is fine." },
  { name: "website", label: "Website", hint: undefined },
] as const;

/** What was filled in, each value saying where it came from until it is changed. */
export function NewStoreFields({
  proposal,
  form,
  onChange,
}: {
  proposal: StoreProposal;
  form: NewStoreValues;
  onChange: (patch: Partial<NewStoreValues>) => void;
}) {
  const id = (name: string) => `new-store-${proposal.id}-${name}`;
  const branch = isBranch(proposal, form);
  return (
    <div className="flex min-w-0 flex-col gap-4">
      {proposal.vendor ? (
        <RadioGroup
          name={id("vendor")}
          legend="Vendor"
          value={form.vendor}
          onChange={(vendor) => onChange({ vendor })}
          options={[
            { value: "existing", label: `A new location of ${proposal.vendor.name}` },
            { value: "new", label: "A new vendor" },
          ]}
        />
      ) : null}
      {branch ? null : (
        <>
          <Field
            id={id("name")}
            label="Store name"
            autoComplete="off"
            required
            value={form.vendor_name}
            onChange={(e) => onChange({ vendor_name: e.target.value })}
            hint={sourceOf(proposal, "name", form.vendor_name)}
          />
          <SelectField
            id={id("kind")}
            label="Kind"
            value={form.kind}
            onChange={(e) => onChange({ kind: e.target.value as VendorKind })}
            hint={sourceOf(proposal, "kind", form.kind)}
          >
            {VENDOR_KINDS.map((k) => (
              <option key={k} value={k}>
                {vendorKindLabel[k]}
              </option>
            ))}
          </SelectField>
        </>
      )}
      <Field
        id={id("location")}
        label="Location name"
        autoComplete="off"
        required
        value={locationName(proposal, form)}
        onChange={(e) => onChange({ location_name: e.target.value })}
        hint="What you call this place, to tell it from another branch."
      />
      {DETAILS.filter((d) => d.name !== "website" || !branch).map(({ name, label, hint }) => (
        <Field
          key={name}
          id={id(name)}
          label={label}
          autoComplete="off"
          value={form[name]}
          onChange={(e) => onChange({ [name]: e.target.value })}
          hint={[sourceOf(proposal, name, form[name]), hint].filter(Boolean).join(" ") || undefined}
        />
      ))}
    </div>
  );
}
