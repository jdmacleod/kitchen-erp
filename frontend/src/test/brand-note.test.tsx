import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { flour, ingredientMatch, units } from "./catalog-fixtures";
import { adminUser, jsonResponse, mockApi, renderApp } from "./helpers";

// Review says when a produce brand will be left out, and lets it be kept (issue 694). Invented.

const id = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9e01";
const potato = {
  ...flour,
  id: "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9e02",
  name: "lantern potato",
  category: "produce",
  category_key: "produce" as const,
};
const field = (value: unknown) => ({ value, source: "page_data", alternatives: [] });
const proposal = {
  id,
  kind: "new_product",
  status: "pending",
  product_id: null,
  capture: {
    id,
    channel: "clip",
    source_url: "https://pellar.example.test/p/1",
    captured_at: "2026-12-30T10:00:00Z",
  },
  fields: { title: field("Lantern potatoes"), brand: field("Pellar Grocer") },
  match: { strong: null, candidates: [], preselect: null },
  listing: null,
  vendor: null,
  price: null,
  photos: [],
  jobs: [],
  decided_at: null,
  result: null,
  created_at: "2026-12-30T10:00:00Z",
};

interface Answer {
  dropped: string | null;
  kind: string;
}

async function open(answer: Answer | ((body: unknown) => Response | Promise<Response>)) {
  const calls = mockApi({
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok" }),
    "GET /units": () => jsonResponse(200, { items: units }),
    "GET /vendors": () => jsonResponse(200, { items: [] }),
    "GET /product-proposals": () => jsonResponse(200, { items: [], counts: {} }),
    "GET /ingredients/search": () => jsonResponse(200, { items: [ingredientMatch(potato)] }),
    [`GET /product-proposals/${id}`]: () => jsonResponse(200, proposal),
    [`POST /product-proposals/${id}/brand-check`]: (call) =>
      typeof answer === "function" ? answer(call.body) : jsonResponse(200, answer),
    [`POST /product-proposals/${id}/accept`]: () =>
      jsonResponse(200, { ...proposal, status: "accepted", result: {} }),
  });
  const user = userEvent.setup();
  renderApp(`/catalog/products/review/${id}`);
  await user.type(await screen.findByRole("combobox", { name: "Ingredient" }), "lantern potato");
  await user.click(await screen.findByRole("option", { name: /lantern potato/ }));
  return { calls, user };
}

const sent = (calls: ReturnType<typeof mockApi>) =>
  calls.find((c) => c.path.endsWith("/accept"))?.body;

describe("a produce brand on the review page", () => {
  it("says it will be left out, with the kind that goes with that", async () => {
    const { calls, user } = await open({ dropped: "loose", kind: "loose" });
    expect(await screen.findByText(/Loose produce is saved without a brand/)).toBeInTheDocument();
    expect(calls.find((c) => c.path.endsWith("/brand-check"))?.body).toMatchObject({
      ingredient_id: potato.id,
    });
    await user.click(screen.getByRole("button", { name: "Accept" }));
    await waitFor(() => expect(sent(calls)).toMatchObject({ kind: "loose", keep_brand: false }));
  });

  it("lets the person keep it", async () => {
    const { calls, user } = await open({ dropped: "store_name", kind: "loose" });
    await screen.findByText(/“Pellar Grocer” is a store's name/);
    await user.click(screen.getByRole("button", { name: "Keep the brand" }));
    expect(screen.getByText("“Pellar Grocer” will be saved as the brand.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Accept" }));
    await waitFor(() => expect(sent(calls)).toMatchObject({ kind: "branded", keep_brand: true }));
  });

  it("waits for the answer to what was just changed", async () => {
    let finish: (r: Response) => void = () => undefined;
    const waiting = new Promise<Response>((resolve) => (finish = resolve));
    const { calls, user } = await open((body) =>
      "pack" in (body as { edits: object }).edits
        ? waiting
        : jsonResponse(200, { dropped: "loose", kind: "loose" }),
    );
    await screen.findByText(/Loose produce is saved without a brand/);
    await user.type(screen.getByLabelText("Pack"), "5 lb");
    const accept = screen.getByRole("button", { name: "Accept" });
    expect(accept).toBeDisabled();
    await waitFor(() =>
      expect(calls.filter((c) => c.path.endsWith("/brand-check")).length).toBeGreaterThan(1),
    );
    expect(accept).toBeDisabled();
    finish(jsonResponse(200, { dropped: null, kind: "branded" }));
    await waitFor(() => expect(accept).toBeEnabled());
    await user.click(accept);
    await waitFor(() => expect(sent(calls)).toMatchObject({ kind: "branded" }));
  });

  it("says nothing when the brand is kept", async () => {
    const { calls } = await open({ dropped: null, kind: "branded" });
    await waitFor(() => expect(calls.some((c) => c.path.endsWith("/brand-check"))).toBe(true));
    expect(screen.queryByRole("button", { name: "Keep the brand" })).not.toBeInTheDocument();
  });
});
