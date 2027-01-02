import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { units } from "./catalog-fixtures";
import { adminUser, errorResponse, jsonResponse, mockApi, renderApp } from "./helpers";

// A maker's page that lists several sizes, and a bundle (issue 683). Invented.

const id = "0192a1b2-3c4d-7e5f-8a6b-1c2d3e4f9d01";
const price = (amount: string) => ({ amount, qty: "1", unit: "each" });
const sizes = [
  { key: "11", name: "Stone-cut Oats - 12 oz", pack: { qty: "12", unit: "oz" }, price: price("6.25"), bundle: false, count: null, on_page: false }, // prettier-ignore
  { key: "33", name: "Stone-cut Oats - 2 jars", pack: { qty: "12", unit: "oz" }, price: price("12.00"), bundle: true, count: 2, on_page: false }, // prettier-ignore
];
const title = { value: "Stone-cut Oats", source: "page_data", via: "maker", alternatives: [] };
const pack = (qty: string) => ({
  value: { qty, unit: "oz" },
  source: "manufacturer",
  alternatives: [],
});

const proposal = (over: Record<string, unknown> = {}) => ({
  id,
  kind: "new_product",
  status: "pending",
  product_id: null,
  capture: {
    id,
    channel: "clip",
    source_url: "https://larkspur.example.test/oats",
    captured_at: "2026-12-30T10:00:00Z",
  },
  fields: { title },
  match: { strong: null, candidates: [], preselect: null },
  listing: null,
  vendor: null,
  maker: {
    name: "Larkspur Foods",
    url: "https://larkspur.example.test/oats",
    price: null,
    bought_at: null,
  },
  sizes,
  chosen_size: null,
  price: null,
  photos: [],
  jobs: [],
  decided_at: null,
  result: null,
  created_at: "2026-12-30T10:00:00Z",
  ...over,
});

function open(start: Record<string, unknown>, answer: () => Response | Promise<Response>) {
  const calls = mockApi({
    "GET /auth/me": () => jsonResponse(200, adminUser),
    "GET /health": () => jsonResponse(200, { status: "ok" }),
    "GET /units": () => jsonResponse(200, { items: units }),
    "GET /vendors": () => jsonResponse(200, { items: [] }),
    "GET /product-proposals": () => jsonResponse(200, { items: [], counts: {} }),
    [`GET /product-proposals/${id}`]: () => jsonResponse(200, proposal(start)),
    [`PUT /product-proposals/${id}/size`]: answer,
  });
  renderApp(`/catalog/products/review/${id}`);
  return calls;
}

const sent = (calls: ReturnType<typeof mockApi>) =>
  calls.filter((c) => c.path.endsWith("/size")).map((c) => c.body);

describe("a maker's page with several sizes", () => {
  it("asks which one before anything can be accepted, then shows only its details", async () => {
    const calls = open({}, () =>
      jsonResponse(200, proposal({ chosen_size: "11", fields: { title, pack: pack("12") } })),
    );
    const user = userEvent.setup();
    const small = await screen.findByRole("radio", { name: /12 oz \$6\.25/ });
    expect(small).not.toBeChecked();
    expect(screen.getByText("Choose which size you buy")).toBeInTheDocument();
    expect(screen.getByTestId("review-summary")).not.toHaveTextContent("12 oz");
    await user.click(small);
    await waitFor(() => expect(screen.getByTestId("review-summary")).toHaveTextContent("12 oz"));
    expect(screen.getByRole("radio", { name: /12 oz \$6\.25/ })).toBeChecked();
    expect(screen.queryByText("Choose which size you buy")).not.toBeInTheDocument();
    expect(sent(calls)).toEqual([{ size: "11" }]);
  });

  it("asks how many a bundle holds, even after another size was chosen", async () => {
    const calls = open({ chosen_size: "11", fields: { title, pack: pack("12") } }, () =>
      jsonResponse(
        200,
        proposal({
          chosen_size: "33",
          fields: { title, pack: pack("36"), pieces: { ...pack("0"), value: { count: "3" } } },
        }),
      ),
    );
    const user = userEvent.setup();
    await user.click(await screen.findByRole("radio", { name: /2 jars 12 oz each/ }));
    // The details shown are still the other size's.
    expect(screen.getByText("Choose which size you buy")).toBeInTheDocument();
    expect(sent(calls)).toEqual([]);
    const many = screen.getByLabelText("How many are in it?");
    expect(many).toHaveValue("2");
    await user.clear(many);
    expect(screen.getByRole("button", { name: "Use this bundle" })).toBeDisabled();
    await user.type(many, "3");
    await user.click(screen.getByRole("button", { name: "Use this bundle" }));
    await waitFor(() => expect(screen.getByTestId("review-summary")).toHaveTextContent("36 oz"));
    expect(sent(calls)).toEqual([{ size: "33", count: 3 }]);
    expect(screen.getByLabelText("How many are in it?")).toHaveValue("3");
    expect(screen.queryByText("Choose which size you buy")).not.toBeInTheDocument();
  });

  it("accepts nothing while a size is being saved", async () => {
    let finish: (r: Response) => void = () => undefined;
    const waiting = new Promise<Response>((resolve) => (finish = resolve));
    open({ chosen_size: "11", fields: { title, pack: pack("12") } }, () => waiting);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("radio", { name: /None of these/ }));
    expect(screen.getByText("Choose which size you buy")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Accept" })).toBeDisabled();
    finish(jsonResponse(200, proposal({ chosen_size: "other" })));
    await waitFor(() =>
      expect(screen.queryByText("Choose which size you buy")).not.toBeInTheDocument(),
    );
  });

  it("remembers a bundle's count when what each holds is unknown", async () => {
    const unknown = [sizes[0], { ...sizes[1], pack: null }];
    const three = { ...pack("3"), value: { qty: "3", unit: "each" } };
    open({ sizes: unknown, chosen_size: "33", fields: { title, pack: three } }, () =>
      jsonResponse(200, proposal()),
    );
    expect(await screen.findByLabelText("How many are in it?")).toHaveValue("3");
  });

  it("goes back to the size before when the choice can't be saved", async () => {
    open({ chosen_size: "11", fields: { title, pack: pack("12") } }, () =>
      errorResponse(409, "proposal_not_pending", "This proposal has already been decided."),
    );
    await userEvent.click(await screen.findByRole("radio", { name: /None of these/ }));
    expect(await screen.findByText(/already been decided/)).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /12 oz \$6\.25/ })).toBeChecked();
  });
});
