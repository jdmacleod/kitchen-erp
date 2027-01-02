import { formatPack } from "../../api/catalog";
import type { Proposal, ReviewCandidate } from "../../api/proposals";

// The products a proposal may be, as the choices review offers.

/** Why the matching product is certain. */
function strongNote(proposal: Proposal): string | undefined {
  switch (proposal.match.strong?.reason) {
    case "identifier":
      return "Same barcode";
    case "listing":
      return proposal.maker ? "Same maker's page" : "Same store page";
    case "lookup":
      return "Looked up for this product";
    default:
      return undefined;
  }
}

/** A similar product as a choice: a maker's page has details to add to it (issue 683). */
function updateLabel(proposal: Proposal, c: { name: string; brand: string | null }): string {
  const verb = proposal.maker ? "Add these details to" : "Update";
  return `${verb} ${c.name}${c.brand ? ` (${c.brand})` : ""}`;
}

export function matchName(
  match: string,
  proposal: Proposal,
  strongName: string | undefined,
): string {
  const pid = match.slice("update:".length);
  if (proposal.match.strong?.product_id === pid && strongName) return strongName;
  return proposal.match.candidates?.find((c) => c.product_id === pid)?.name ?? "product";
}

/** What a candidate's verdict says beside it (2P). A note informs; it never preselects. */
function verdictNote(c: ReviewCandidate): string {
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

export function matchOptions(proposal: Proposal, strongName: string | undefined): MatchOption[] {
  const out: MatchOption[] = [];
  const strong = proposal.match.strong;
  if (strong)
    out.push({
      value: `update:${strong.product_id}`,
      label: `Update ${strongName ?? "the matching product"}`,
      note: strongNote(proposal),
    });
  if (proposal.candidates) {
    for (const c of proposal.candidates) {
      if (c.product_id === strong?.product_id) continue;
      const pack = formatPack(c.pack_qty, c.pack_unit, c.pack_count, c.piece_name);
      out.push({
        value: `update:${c.product_id}`,
        label: updateLabel(proposal, c),
        note: [verdictNote(c), c.brand_note].filter(Boolean).join(" · "),
        pack: pack || undefined,
        candidate: c,
      });
    }
  } else {
    for (const c of proposal.match.candidates ?? []) {
      if (c.product_id === strong?.product_id) continue;
      out.push({
        value: `update:${c.product_id}`,
        label: updateLabel(proposal, c),
        note: "Similar name",
      });
    }
  }
  out.push({ value: "new", label: "Create new product" });
  return out;
}
