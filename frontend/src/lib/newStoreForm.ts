// What the New stores form starts with and sends (docs/spec/19, 6D). No rendering.

import type { VendorKind } from "../api/geo";
import type {
  ProposedField,
  ProposedSource,
  StoreProposal,
  StoreProposalAccept,
  StoreProposalDecided,
} from "../api/storeProposals";
import type { LatLon } from "./latlon";

export const SOURCES: Record<ProposedSource, string> = {
  person: "Typed on the phone.",
  receipt: "From the receipt.",
  map: "From the map.",
  osm: "From OpenStreetMap.",
  phone: "Where the receipt was scanned. Move the pin if the shop is elsewhere.",
  default: "A guess: nothing said which kind.",
};

export interface NewStoreValues {
  vendor: "existing" | "new";
  vendor_name: string;
  kind: VendorKind;
  /** Null until typed: it follows the vendor's name, or the branch's address. */
  location_name: string | null;
  address: string;
  phone: string;
  store_number: string;
  opening_hours: string;
  website: string;
}

export function startingValues(p: StoreProposal): NewStoreValues {
  const given = (f: ProposedField) => p.fields[f]?.value ?? "";
  return {
    vendor: p.vendor ? "existing" : "new",
    vendor_name: given("name"),
    kind: (p.fields.kind?.value ?? "independent") as VendorKind,
    location_name: null,
    address: given("address"),
    phone: given("phone"),
    store_number: given("store_number"),
    opening_hours: given("opening_hours"),
    website: given("website"),
  };
}

/** Whether the form adds a location to a vendor the household has. */
export const isBranch = (p: StoreProposal, form: NewStoreValues) =>
  p.vendor !== null && form.vendor === "existing";

/** What a branch of a known vendor is called until someone says better. */
function branchName(p: StoreProposal): string {
  const street = p.fields.address?.value.split(",")[0].trim();
  if (street) return street;
  return p.fields.store_number ? `Store ${p.fields.store_number.value}` : "";
}

export function locationName(p: StoreProposal, form: NewStoreValues): string {
  return form.location_name ?? (isBranch(p, form) ? branchName(p) : form.vendor_name);
}

/** Where a value came from, while it is still the one proposed. */
export function sourceOf(p: StoreProposal, field: ProposedField, now: string) {
  const was = p.fields[field];
  return was?.value === now ? SOURCES[was.source] : undefined;
}

/** What to send, or what is missing in words. */
export function toAccept(
  p: StoreProposal,
  form: NewStoreValues,
  pin: LatLon | null,
): StoreProposalAccept | string {
  const vendor = isBranch(p, form) ? p.vendor : null;
  if (!vendor && !form.vendor_name.trim()) return "A store name is required.";
  const name = locationName(p, form).trim();
  if (!name) return "A location name is required.";
  if (!pin) return "Place the pin: click the map, or give the coordinates.";
  const body: StoreProposalAccept = {
    ...(vendor
      ? { vendor_id: vendor.id }
      : { vendor_name: form.vendor_name.trim(), kind: form.kind }),
    location_name: name,
    lat: pin.lat,
    lon: pin.lon,
  };
  for (const f of ["address", "phone", "store_number", "opening_hours"] as const)
    if (form[f].trim()) body[f] = form[f].trim();
  if (!vendor && form.website.trim()) body.website = form.website.trim();
  return body;
}

/** Vendor and location in one, without saying a vendor's name twice. */
export function storeName(s: { vendor_name: string; location_name: string }): string {
  return s.location_name.toLowerCase().startsWith(s.vendor_name.toLowerCase())
    ? s.location_name
    : `${s.vendor_name} ${s.location_name}`;
}

/** "Its 2 receipts went to Quillfish Saltmarsh." */
export function filed(p: StoreProposal, store: StoreProposalDecided | undefined): string {
  if (!store) return "";
  const n = p.receipts.length;
  const where = storeName(store);
  return n === 1 ? `Its receipt went to ${where}.` : `Its ${n} receipts went to ${where}.`;
}
